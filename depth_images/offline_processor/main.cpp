// Copyright (c) Microsoft Corporation. All rights reserved.
// Licensed under the MIT License.

#include <iostream>
#include <fstream>
#include <string>
#include <iomanip>
#include <thread>
#include <mutex>
#include <queue>
#include <atomic>
#include <condition_variable>
#include <chrono> 

#include <k4a/k4a.h>
#include <k4arecord/playback.h>
#include <k4abt.h>
#include <nlohmann/json.hpp>

#include <BodyTrackingHelpers.h>
#include <Utilities.h>

using namespace std;
using namespace nlohmann;

// Thread-safe queue for captures
struct CaptureQueueItem
{
    k4a_capture_t capture;
    int frame_id;
    bool is_end;
};

class ThreadSafeCaptureQueue
{
private:
    queue<CaptureQueueItem> queue_;
    mutex mutex_;
    condition_variable cv_;
    const size_t max_size_ = 30; // Limit queue size to prevent memory overflow

public:
    void push(CaptureQueueItem item)
    {
        unique_lock<mutex> lock(mutex_);
        cv_.wait(lock, [this] { return queue_.size() < max_size_; });
        queue_.push(item);
        cv_.notify_one();
    }

    bool pop(CaptureQueueItem& item)
    {
        unique_lock<mutex> lock(mutex_);
        cv_.wait(lock, [this] { return !queue_.empty(); });
        item = queue_.front();
        queue_.pop();
        cv_.notify_one();
        return true;
    }

    size_t size()
    {
        lock_guard<mutex> lock(mutex_);
        return queue_.size();
    }
};

// Thread-safe storage for results
struct FrameResult
{
    json frame_json;
    int frame_id;
};

class ThreadSafeResultStorage
{
private:
    map<int, json> results_;
    mutex mutex_;
    int next_expected_frame_ = 0;

public:
    void add_result(int frame_id, json frame_json)
    {
        lock_guard<mutex> lock(mutex_);
        results_[frame_id] = frame_json;
    }

    bool get_next_sequential_results(json& frames_json)
    {
        lock_guard<mutex> lock(mutex_);

        while (results_.count(next_expected_frame_))
        {
            frames_json.push_back(results_[next_expected_frame_]);
            results_.erase(next_expected_frame_);
            next_expected_frame_++;
        }

        return results_.empty();
    }

    bool has_remaining_results()
    {
        lock_guard<mutex> lock(mutex_);
        return !results_.empty();
    }
};

bool check_depth_image_exists(k4a_capture_t capture)
{
    k4a_image_t depth = k4a_capture_get_depth_image(capture);
    if (depth != nullptr)
    {
        k4a_image_release(depth);
        return true;
    }
    return false;
}

// Reader thread: reads frames from MKV file
void reader_thread_func(const char* input_path, ThreadSafeCaptureQueue& capture_queue, atomic<bool>& reader_failed)
{
    k4a_playback_t playback_handle = nullptr;
    k4a_result_t result = k4a_playback_open(input_path, &playback_handle);

    if (result != K4A_RESULT_SUCCEEDED)
    {
        cerr << "Reader: Cannot open recording at " << input_path << endl;
        reader_failed = true;
        CaptureQueueItem end_item = { nullptr, -1, true };
        capture_queue.push(end_item);
        return;
    }

    int frame_count = 0;
    while (true)
    {
        k4a_capture_t capture_handle = nullptr;
        k4a_stream_result_t stream_result = k4a_playback_get_next_capture(playback_handle, &capture_handle);

        if (stream_result == K4A_STREAM_RESULT_EOF)
        {
            break;
        }

        if (stream_result == K4A_STREAM_RESULT_SUCCEEDED)
        {
            if (check_depth_image_exists(capture_handle))
            {
                CaptureQueueItem item = { capture_handle, frame_count, false };
                capture_queue.push(item);
            }
            else
            {
                k4a_capture_release(capture_handle);
            }
        }
        else
        {
            cerr << "Reader: Stream error at frame " << frame_count << endl;
            reader_failed = true;
            break;
        }

        frame_count++;
    }

    // Send end signal
    CaptureQueueItem end_item = { nullptr, -1, true };
    capture_queue.push(end_item);

    k4a_playback_close(playback_handle);
    cout << "Reader: Finished reading " << frame_count << " frames" << endl;
}

// Processor thread: processes captures through body tracker
void processor_thread_func(k4abt_tracker_t tracker,
    ThreadSafeCaptureQueue& capture_queue,
    ThreadSafeResultStorage& result_storage,
    atomic<bool>& processor_failed,
    atomic<int>& processed_count)
{
    while (true)
    {
        CaptureQueueItem item;
        capture_queue.pop(item);

        if (item.is_end)
        {
            break;
        }

        // Enqueue capture to tracker (non-blocking)
        k4a_wait_result_t queue_result = k4abt_tracker_enqueue_capture(tracker, item.capture, K4A_WAIT_INFINITE);
        k4a_capture_release(item.capture);

        if (queue_result != K4A_WAIT_RESULT_SUCCEEDED)
        {
            cerr << "Processor: Failed to enqueue capture at frame " << item.frame_id << endl;
            processor_failed = true;
            break;
        }

        // Pop result
        k4abt_frame_t body_frame = nullptr;
        k4a_wait_result_t pop_result = k4abt_tracker_pop_result(tracker, &body_frame, K4A_WAIT_INFINITE);

        if (pop_result != K4A_WAIT_RESULT_SUCCEEDED)
        {
            cerr << "Processor: Failed to pop result at frame " << item.frame_id << endl;
            processor_failed = true;
            break;
        }

        // Extract body tracking data
        uint32_t num_bodies = k4abt_frame_get_num_bodies(body_frame);
        uint64_t timestamp = k4abt_frame_get_device_timestamp_usec(body_frame);

        json frame_result_json;
        frame_result_json["timestamp_usec"] = timestamp;
        frame_result_json["frame_id"] = item.frame_id;
        frame_result_json["num_bodies"] = num_bodies;
        frame_result_json["bodies"] = json::array();

        for (uint32_t i = 0; i < num_bodies; i++)
        {
            k4abt_skeleton_t skeleton;
            VERIFY(k4abt_frame_get_body_skeleton(body_frame, i, &skeleton), "Get body from body frame failed!");

            json body_result_json;
            int body_id = k4abt_frame_get_body_id(body_frame, i);
            body_result_json["body_id"] = body_id;

            for (int j = 0; j < (int)K4ABT_JOINT_COUNT; j++)
            {
                body_result_json["joint_positions"].push_back({
                    skeleton.joints[j].position.xyz.x,
                    skeleton.joints[j].position.xyz.y,
                    skeleton.joints[j].position.xyz.z
                    });

                body_result_json["joint_orientations"].push_back({
                    skeleton.joints[j].orientation.wxyz.w,
                    skeleton.joints[j].orientation.wxyz.x,
                    skeleton.joints[j].orientation.wxyz.y,
                    skeleton.joints[j].orientation.wxyz.z
                    });
            }
            frame_result_json["bodies"].push_back(body_result_json);
        }

        result_storage.add_result(item.frame_id, frame_result_json);
        k4abt_frame_release(body_frame);

        processed_count++;
        cout << "Processed frame " << item.frame_id << " (queue size: " << capture_queue.size() << ")\r" << flush;
    }

    cout << "\nProcessor: Finished processing" << endl;
}

bool process_mkv_offline(const char* input_path, const char* output_path,
    k4abt_tracker_configuration_t tracker_config = K4ABT_TRACKER_CONFIG_DEFAULT)
{
    auto start_time = std::chrono::high_resolution_clock::now(); // start timer

    // Get calibration first
    k4a_playback_t playback_handle = nullptr;
    k4a_result_t result = k4a_playback_open(input_path, &playback_handle);
    if (result != K4A_RESULT_SUCCEEDED)
    {
        cerr << "Cannot open recording at " << input_path << endl;
        return false;
    }

    k4a_calibration_t calibration;
    result = k4a_playback_get_calibration(playback_handle, &calibration);
    k4a_playback_close(playback_handle);

    if (result != K4A_RESULT_SUCCEEDED)
    {
        cerr << "Failed to get calibration" << endl;
        return false;
    }

    // Create body tracker
    k4abt_tracker_t tracker = NULL;
    if (K4A_RESULT_SUCCEEDED != k4abt_tracker_create(&calibration, tracker_config, &tracker))
    {
        cerr << "Body tracker initialization failed!" << endl;
        return false;
    }

    cout << "Tracking " << input_path << " (multithreaded mode)" << endl;

    // Thread synchronization
    ThreadSafeCaptureQueue capture_queue;
    ThreadSafeResultStorage result_storage;
    atomic<bool> reader_failed(false);
    atomic<bool> processor_failed(false);
    atomic<int> processed_count(0);

    // Start threads
    thread reader_thread(reader_thread_func, input_path, ref(capture_queue), ref(reader_failed));
    thread processor_thread(processor_thread_func, tracker, ref(capture_queue),
        ref(result_storage), ref(processor_failed), ref(processed_count));

    // Wait for threads to complete
    reader_thread.join();
    processor_thread.join();

    // Check for failures
    if (reader_failed || processor_failed)
    {
        k4abt_tracker_shutdown(tracker);
        k4abt_tracker_destroy(tracker);
        return false;
    }

    // Build JSON output
    json json_output;
    json_output["k4abt_sdk_version"] = K4ABT_VERSION_STR;
    json_output["source_file"] = input_path;

    json_output["joint_names"] = json::array();
    for (int i = 0; i < (int)K4ABT_JOINT_COUNT; i++)
    {
        json_output["joint_names"].push_back(g_jointNames.find((k4abt_joint_id_t)i)->second);
    }

    json_output["bone_list"] = json::array();
    for (int i = 0; i < (int)g_boneList.size(); i++)
    {
        json_output["bone_list"].push_back({
            g_jointNames.find(g_boneList[i].first)->second,
            g_jointNames.find(g_boneList[i].second)->second
            });
    }

    // Collect all results in order
    json frames_json = json::array();
    result_storage.get_next_sequential_results(frames_json);
    json_output["frames"] = frames_json;

    cout << "\nDONE - Processed " << processed_count << " frames" << endl;

    // Save to file
    ofstream output_file(output_path);
    output_file << setw(4) << json_output << endl;
    cout << "Results saved in " << output_path << endl;

    k4abt_tracker_shutdown(tracker);
    k4abt_tracker_destroy(tracker);

    // --- Skriv hvor lang tid prosesseringen tok ---
    auto end_time = std::chrono::high_resolution_clock::now();
    auto duration = std::chrono::duration_cast<std::chrono::seconds>(end_time - start_time).count();
    cout << "Total processing time: " << duration << " seconds" << endl;

    return true;
}

void PrintUsage()
{
#ifdef _WIN32
    cout << "Usage: k4abt_offline_processor.exe <input_mkv_file> <output_json_file> [processing_mode] [-model MODEL_FILE_PATH]\n\t[Optional] processing_mode\n\t\tCPU\n\t\tCUDA\n\t\tTensorRT\n\t\tDirectML ( default )" << endl;
#else
    cout << "Usage: k4abt_offline_processor.exe <input_mkv_file> <output_json_file> [processing_mode] [-model MODEL_FILE_PATH]\n\t[Optional] processing_mode\n\t\tCPU\n\t\tCUDA ( default )\n\t\tTensorRT" << endl;
#endif
}

bool ProcessArguments(k4abt_tracker_configuration_t& tracker_config, int argc, char** argv)
{
    if (argc < 3)
    {
        PrintUsage();
        return false;
    }

    for (int i = 3; i < argc; i++)
    {
        if (0 == strcmp(argv[i], "TensorRT"))
        {
            tracker_config.processing_mode = K4ABT_TRACKER_PROCESSING_MODE_GPU_TENSORRT;
        }
        else if (0 == strcmp(argv[i], "CUDA"))
        {
            tracker_config.processing_mode = K4ABT_TRACKER_PROCESSING_MODE_GPU_CUDA;
        }
        else if (0 == strcmp(argv[i], "CPU"))
        {
            tracker_config.processing_mode = K4ABT_TRACKER_PROCESSING_MODE_CPU;
        }
#ifdef _WIN32
        else if (0 == strcmp(argv[i], "DirectML"))
        {
            tracker_config.processing_mode = K4ABT_TRACKER_PROCESSING_MODE_GPU_DIRECTML;
        }
#endif
        else if (0 == strcmp(argv[i], "-model"))
        {
            if (i < argc - 1)
                tracker_config.model_path = argv[++i];
            else
            {
                printf("Error: model filepath missing\n");
                PrintUsage();
                return false;
            }
        }
        else
        {
            PrintUsage();
            return false;
        }
    }
    return true;
}

int main(int argc, char** argv)
{
    k4abt_tracker_configuration_t tracker_config = K4ABT_TRACKER_CONFIG_DEFAULT;
    if (!ProcessArguments(tracker_config, argc, argv))
        return -1;
    return process_mkv_offline(argv[1], argv[2], tracker_config) ? 0 : -1;
}