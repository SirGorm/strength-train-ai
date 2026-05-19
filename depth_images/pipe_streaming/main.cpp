// Copyright (c) Microsoft Corporation. All rights reserved.
// Licensed under the MIT License.

#include <k4a/k4a.h>
#include <k4arecord/record.h>
#include <windows.h>
#include <stdio.h>
#include <tchar.h>
#include <iostream>
#include <thread>
#include <atomic>
#include <chrono>
#include <csignal>
#include <string>
#include <conio.h>  // For _kbhit() and _getch()
#include <mutex>    // ADDED: For thread-safe recording control
#include <iomanip>  // ADDED: For timestamp formatting
#include <sstream>  // ADDED: For string formatting

using namespace std::chrono;

// Frame configuration for COLOR streaming (1080p)
#define COLOR_WIDTH 1920
#define COLOR_HEIGHT 1080
#define COLOR_BYTES_PER_PIXEL 3  // RGB
#define COLOR_BUFSIZE COLOR_WIDTH * COLOR_HEIGHT * COLOR_BYTES_PER_PIXEL
#define BUFSIZE 512

// MODIFIED: Global variables for multi-recording support
k4a_device_t device = NULL;
k4a_record_t recording = NULL;
std::atomic_bool exiting(false);
std::atomic_bool recording_active(false);
std::mutex recording_mutex;  // ADDED: Protect recording state transitions
int recording_counter = 0;   // ADDED: Track recording number
std::string base_recording_name = "recording"; // ADDED: Base name for auto-generated files
steady_clock::time_point recording_start_time; // ADDED: Track individual recording time

// REMOVED: recording_started, recording_paused, pause_start_time, total_paused_time
// REMOVED: recording_length_seconds (can be added per-recording if needed)
// REMOVED: recording_filename_global (now auto-generated)

// Function declarations
DWORD WINAPI PipeInstanceThread(LPVOID lpvParam);
void signal_handler(int s);
void cleanup();
void keyboard_handler();
std::string generate_filename();           // ADDED: Generate unique filename
int start_new_recording();                 // ADDED: Start recording helper
void stop_current_recording();             // ADDED: Stop recording helper

int main(int argc, char** argv)
{
    // Setup signal handler
    signal(SIGINT, signal_handler);

    // MODIFIED: Optional base filename from command line
    if (argc > 1)
    {
        base_recording_name = argv[1];
    }

    std::cout << "=== Azure Kinect Multi-Recording Controller ===" << std::endl;
    std::cout << "Recording base name: " << base_recording_name << "_XXX.mkv" << std::endl;
    std::cout << "Recording: Color + Depth + IR" << std::endl;
    std::cout << "Streaming: Color only (RGB)" << std::endl;
    std::cout << "\n--- CONTROLS ---" << std::endl;
    std::cout << "Press 'R' to START/STOP recording (toggle)" << std::endl;
    std::cout << "Press 'Q' or Ctrl+C to QUIT" << std::endl;
    std::cout << "----------------\n" << std::endl;

    // Setup device
    uint32_t device_count = k4a_device_get_installed_count();
    if (device_count == 0)
    {
        std::cerr << "No K4A devices found" << std::endl;
        return 1;
    }

    if (K4A_FAILED(k4a_device_open(K4A_DEVICE_DEFAULT, &device)))
    {
        std::cerr << "Failed to open device" << std::endl;
        return 1;
    }

    // Get serial number
    char serial_number[256];
    size_t serial_size = sizeof(serial_number);
    if (K4A_SUCCEEDED(k4a_device_get_serialnum(device, serial_number, &serial_size)))
    {
        std::cout << "Device serial: " << serial_number << std::endl;
    }

    // Configure device - ENABLE ALL (Color + Depth + IR)
    k4a_device_configuration_t config = K4A_DEVICE_CONFIG_INIT_DISABLE_ALL;
    config.color_format = K4A_IMAGE_FORMAT_COLOR_MJPG;
    config.color_resolution = K4A_COLOR_RESOLUTION_1080P;
    config.depth_mode = K4A_DEPTH_MODE_NFOV_UNBINNED;
    config.camera_fps = K4A_FRAMES_PER_SECOND_30;
    config.synchronized_images_only = true;

    // Start cameras
    if (K4A_FAILED(k4a_device_start_cameras(device, &config)))
    {
        std::cerr << "Failed to start cameras" << std::endl;
        k4a_device_close(device);
        return 1;
    }

    // Wait for first capture
    k4a_capture_t capture;
    steady_clock::time_point start = steady_clock::now();
    bool device_ready = false;
    while ((steady_clock::now() - start) < seconds(10))
    {
        if (k4a_device_get_capture(device, &capture, 100) == K4A_WAIT_RESULT_SUCCEEDED)
        {
            k4a_capture_release(capture);
            std::cout << "Device ready - Color, Depth, and IR enabled" << std::endl;
            device_ready = true;
            break;
        }
    }

    if (!device_ready)
    {
        std::cerr << "Timeout waiting for first capture" << std::endl;
        cleanup();
        return 1;
    }

    std::cout << "\nReady! Press 'R' to start first recording..." << std::endl;

    // Start keyboard handler thread
    std::thread keyboard_thread(keyboard_handler);

    // Start pipe server in separate thread
    std::thread pipe_thread([]() {
        LPTSTR lpszPipename = const_cast<LPSTR>(TEXT("\\\\.\\pipe\\mynamedpipe"));

        std::cout << "Starting Named Pipe Server on " << lpszPipename << std::endl;
        std::cout << "Stream will send COLOR images (RGB) only" << std::endl;

        while (!exiting)
        {
            HANDLE hPipe = CreateNamedPipe(
                lpszPipename,
                PIPE_ACCESS_DUPLEX,
                PIPE_TYPE_MESSAGE | PIPE_READMODE_MESSAGE | PIPE_WAIT,
                PIPE_UNLIMITED_INSTANCES,
                COLOR_BUFSIZE,
                COLOR_BUFSIZE,
                0,
                NULL);

            if (hPipe == INVALID_HANDLE_VALUE)
            {
                std::cerr << "CreateNamedPipe failed, GLE=" << GetLastError() << std::endl;
                return;
            }

            BOOL fConnected = ConnectNamedPipe(hPipe, NULL) ?
                TRUE : (GetLastError() == ERROR_PIPE_CONNECTED);

            if (fConnected && !exiting)
            {
                std::cout << "Python client connected - streaming COLOR images" << std::endl;
                PipeInstanceThread((LPVOID)hPipe);
            }
            else
            {
                CloseHandle(hPipe);
            }
        }
        });

    // MODIFIED: Main capture loop - simplified for multi-recording
    const int32_t TIMEOUT_IN_MS = 1000;
    capture = NULL;

    while (!exiting)
    {
        // Get capture
        k4a_wait_result_t result = k4a_device_get_capture(device, &capture, TIMEOUT_IN_MS);

        if (result == K4A_WAIT_RESULT_TIMEOUT)
        {
            continue;
        }
        else if (result != K4A_WAIT_RESULT_SUCCEEDED)
        {
            std::cerr << "Failed to get capture" << std::endl;
            break;
        }

        // MODIFIED: Thread-safe write to recording if active
        if (recording_active.load())
        {
            std::lock_guard<std::mutex> lock(recording_mutex);

            // Double-check after acquiring lock (may have changed)
            if (recording_active.load() && recording != NULL)
            {
                if (K4A_FAILED(k4a_record_write_capture(recording, capture)))
                {
                    std::cerr << "Failed to write capture to recording" << std::endl;
                }
            }
        }

        k4a_capture_release(capture);

        // Small delay to prevent CPU overload
        std::this_thread::sleep_for(std::chrono::milliseconds(1));
    }

    // Cleanup
    std::cout << "\nStopping..." << std::endl;

    // ADDED: Stop any active recording before exit
    if (recording_active.load())
    {
        stop_current_recording();
    }

    exiting = true;

    if (keyboard_thread.joinable())
    {
        keyboard_thread.join();
    }

    if (pipe_thread.joinable())
    {
        pipe_thread.join();
    }

    cleanup();

    std::cout << "Done!" << std::endl;

    return 0;
}

// MODIFIED: Keyboard handler with toggle logic
void keyboard_handler()
{
    while (!exiting)
    {
        if (_kbhit())
        {
            int key = _getch();

            // Convert to uppercase
            if (key >= 'a' && key <= 'z')
            {
                key = key - 'a' + 'A';
            }

            if (key == 'R')
            {
                // MODIFIED: Toggle recording on/off
                if (!recording_active.load())
                {
                    // Start new recording
                    std::cout << "\n[R] Starting new recording..." << std::endl;

                    if (start_new_recording() == 0)
                    {
                        std::cout << "[RECORDING] Recording #" << recording_counter << " started!" << std::endl;
                    }
                    else
                    {
                        std::cerr << "[ERROR] Failed to start recording" << std::endl;
                    }
                }
                else
                {
                    // Stop current recording
                    auto duration = duration_cast<seconds>(steady_clock::now() - recording_start_time);
                    std::cout << "\n[R] Stopping recording (duration: " << duration.count() << "s)..." << std::endl;

                    stop_current_recording();

                    std::cout << "[STOPPED] Recording saved. Ready for next recording." << std::endl;
                }
            }
            else if (key == 'Q')
            {
                // Quit
                std::cout << "\n[Q] Quitting..." << std::endl;
                exiting = true;
                break;
            }
        }

        std::this_thread::sleep_for(std::chrono::milliseconds(100));
    }
}

// ADDED: Generate unique filename with timestamp or counter
std::string generate_filename()
{
    // Option 1: Counter-based (recording_001.mkv, recording_002.mkv, ...)
    std::ostringstream oss;
    oss << base_recording_name << "_" << std::setfill('0') << std::setw(3) << recording_counter << ".mkv";

    // Option 2: Timestamp-based (uncomment to use)
    /*
    auto now = std::chrono::system_clock::now();
    auto time_t_now = std::chrono::system_clock::to_time_t(now);
    auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(now.time_since_epoch()) % 1000;

    std::tm tm_now;
    localtime_s(&tm_now, &time_t_now);

    std::ostringstream oss;
    oss << base_recording_name << "_"
        << std::put_time(&tm_now, "%Y%m%d_%H%M%S")
        << "_" << std::setfill('0') << std::setw(3) << ms.count()
        << ".mkv";
    */

    return oss.str();
}

// ADDED: Start new recording with thread-safe state management
int start_new_recording()
{
    std::lock_guard<std::mutex> lock(recording_mutex);

    // Safety check: shouldn't happen, but prevent double-start
    if (recording != NULL)
    {
        std::cerr << "Warning: Recording already active, stopping first..." << std::endl;
        k4a_record_flush(recording);
        k4a_record_close(recording);
        recording = NULL;
    }

    // Increment counter and generate filename
    recording_counter++;
    std::string filename = generate_filename();

    std::cout << "Creating file: " << filename << std::endl;

    // Configure device - ENABLE ALL (Color + Depth + IR)
    k4a_device_configuration_t config = K4A_DEVICE_CONFIG_INIT_DISABLE_ALL;
    config.color_format = K4A_IMAGE_FORMAT_COLOR_MJPG;
    config.color_resolution = K4A_COLOR_RESOLUTION_1080P;
    config.depth_mode = K4A_DEPTH_MODE_NFOV_UNBINNED;
    config.camera_fps = K4A_FRAMES_PER_SECOND_30;
    config.synchronized_images_only = true;

    // Create recording
    if (K4A_FAILED(k4a_record_create(filename.c_str(), device, config, &recording)))
    {
        std::cerr << "Failed to create recording file: " << filename << std::endl;
        recording_counter--; // Roll back counter
        return 1;
    }

    // Write header
    if (K4A_FAILED(k4a_record_write_header(recording)))
    {
        std::cerr << "Failed to write recording header" << std::endl;
        k4a_record_close(recording);
        recording = NULL;
        recording_counter--; // Roll back counter
        return 1;
    }

    // Set recording state and start time
    recording_start_time = steady_clock::now();
    recording_active = true;

    return 0;
}

// ADDED: Stop current recording with proper cleanup
void stop_current_recording()
{
    std::lock_guard<std::mutex> lock(recording_mutex);

    // Mark as inactive first (stops writes immediately)
    recording_active = false;

    if (recording != NULL)
    {
        std::cout << "Flushing recording..." << std::endl;
        k4a_record_flush(recording);

        std::cout << "Closing recording file..." << std::endl;
        k4a_record_close(recording);

        recording = NULL;
    }
}

// MODIFIED: Cleanup - simplified
void cleanup()
{
    // Stop any active recording
    if (recording_active.load())
    {
        stop_current_recording();
    }

    if (device != NULL)
    {
        k4a_device_stop_cameras(device);
        k4a_device_close(device);
        device = NULL;
    }
}

void signal_handler(int s)
{
    (void)s;
    if (!exiting)
    {
        std::cout << "\nCtrl+C detected - Stopping..." << std::endl;
        exiting = true;
    }
}

DWORD WINAPI PipeInstanceThread(LPVOID lpvParam)
{
    HANDLE hHeap = GetProcessHeap();
    TCHAR* pchRequest = (TCHAR*)HeapAlloc(hHeap, 0, BUFSIZE * sizeof(TCHAR));
    TCHAR* pchReply = (TCHAR*)HeapAlloc(hHeap, 0, COLOR_BUFSIZE);

    if (!pchRequest || !pchReply)
    {
        std::cerr << "Memory allocation failed" << std::endl;
        if (pchRequest) HeapFree(hHeap, 0, pchRequest);
        if (pchReply) HeapFree(hHeap, 0, pchReply);
        return -1;
    }

    HANDLE hPipe = (HANDLE)lpvParam;
    DWORD cbBytesRead = 0, cbWritten = 0;
    BOOL fSuccess = FALSE;

    const int32_t TIMEOUT_IN_MS = 1000;

    while (!exiting)
    {
        // Read client request
        fSuccess = ReadFile(hPipe, pchRequest, BUFSIZE * sizeof(TCHAR), &cbBytesRead, NULL);

        if (!fSuccess || cbBytesRead == 0)
        {
            if (GetLastError() == ERROR_BROKEN_PIPE)
            {
                std::cout << "Python client disconnected" << std::endl;
            }
            break;
        }

        // ADDED: Check for recording control commands
        std::string request_str(reinterpret_cast<char*>(pchRequest), cbBytesRead);

        if (request_str.find("START_RECORDING") != std::string::npos)
        {
            std::cout << "[PIPE] Received START_RECORDING command from Python" << std::endl;

            if (!recording_active.load())
            {
                if (start_new_recording() == 0)
                {
                    std::cout << "[PIPE] Recording #" << recording_counter << " started via Python command" << std::endl;
                }
                else
                {
                    std::cerr << "[PIPE] Failed to start recording" << std::endl;
                }
            }
            else
            {
                std::cout << "[PIPE] Recording already active" << std::endl;
            }
        }
        else if (request_str.find("STOP_RECORDING") != std::string::npos)
        {
            std::cout << "[PIPE] Received STOP_RECORDING command from Python" << std::endl;

            if (recording_active.load())
            {
                auto duration = duration_cast<seconds>(steady_clock::now() - recording_start_time);
                std::cout << "[PIPE] Stopping recording (duration: " << duration.count() << "s)..." << std::endl;

                stop_current_recording();

                std::cout << "[PIPE] Recording saved via Python command" << std::endl;
            }
            else
            {
                std::cout << "[PIPE] No active recording to stop" << std::endl;
            }
        }

        // Get capture for streaming
        k4a_capture_t capture = NULL;
        k4a_wait_result_t result = k4a_device_get_capture(device, &capture, TIMEOUT_IN_MS);

        if (result != K4A_WAIT_RESULT_SUCCEEDED)
        {
            DWORD zeroBytes = 0;
            WriteFile(hPipe, pchReply, 0, &zeroBytes, NULL);
            continue;
        }

        // Get ONLY color image for streaming
        k4a_image_t color_image = k4a_capture_get_color_image(capture);

        if (color_image)
        {
            // Get color image buffer
            uint8_t* color_buf = k4a_image_get_buffer(color_image);
            size_t color_size = k4a_image_get_size(color_image);
            k4a_image_format_t format = k4a_image_get_format(color_image);

            // Check if we need to decompress MJPEG
            if (format == K4A_IMAGE_FORMAT_COLOR_MJPG)
            {
                // For MJPEG, we need to send the compressed data
                // Python client will need to decode it
                DWORD bytesToWrite = (DWORD)min(color_size, (size_t)COLOR_BUFSIZE);
                memcpy(pchReply, color_buf, bytesToWrite);

                fSuccess = WriteFile(hPipe, pchReply, bytesToWrite, &cbWritten, NULL);

                if (!fSuccess)
                {
                    std::cerr << "WriteFile failed" << std::endl;
                }
            }
            else
            {
                // For uncompressed formats, send directly
                DWORD bytesToWrite = (DWORD)min(color_size, (size_t)COLOR_BUFSIZE);
                memcpy(pchReply, color_buf, bytesToWrite);

                fSuccess = WriteFile(hPipe, pchReply, bytesToWrite, &cbWritten, NULL);

                if (!fSuccess)
                {
                    std::cerr << "WriteFile failed" << std::endl;
                }
            }

            k4a_image_release(color_image);
        }
        else
        {
            DWORD zeroBytes = 0;
            WriteFile(hPipe, pchReply, 0, &zeroBytes, NULL);
        }

        k4a_capture_release(capture);
    }

    FlushFileBuffers(hPipe);
    DisconnectNamedPipe(hPipe);
    CloseHandle(hPipe);

    HeapFree(hHeap, 0, pchRequest);
    HeapFree(hHeap, 0, pchReply);

    std::cout << "Pipe thread exiting" << std::endl;

    return 0;
}