from ui.camera_window import CameraStreamWindow
from ui.marker_editor import MarkerEditorDialog
from utils.markers import MarkerItem
from collections import deque
from PyQt5 import QtCore, QtWidgets
from datetime import datetime
from pathlib import Path

import csv
import numpy as np
import logging
import pyqtgraph as pg
import time
import json
import queue
import subprocess
import os

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
PIPE_STREAMING_EXE = str(_PROJECT_ROOT / "depth_images" / "pipe_streaming_example.exe")
KINECT_MKV_SOURCE  = str(_PROJECT_ROOT / "depth_images")


class PlotWindow(QtWidgets.QMainWindow):
    """Main window for displaying and analyzing real-time data from the BioPoint device."""

    def __init__(self, worker, kinect_worker):
        super().__init__()

        self.worker = worker
        self.kinect_worker = kinect_worker
        self.camera_window = None
        self.window_length_seconds = 20
        self.MAX_DISPLAY_POINTS = 2000
        
        # Define channel names and sampling frequencies
        self.channel_names = ["EMG", "ECG", "Temperature", "EDA", "PPG", "IMU"]
        self.FS = {"emg": 2000, "ecg": 500, "temperature": 1, "eda": 50, "ppg": 100, "imu": 100}

        # Initialize data buffers
        self.data_buffers = {
            "emg": deque(maxlen=self.FS["emg"] * self.window_length_seconds),
            "ecg": deque(maxlen=self.FS["ecg"] * self.window_length_seconds),
            "temperature": deque(maxlen=self.FS["temperature"] * self.window_length_seconds),
            "eda": deque(maxlen=self.FS["eda"] * self.window_length_seconds),
            "ppg_blue": deque(maxlen=int(self.FS["ppg"] * self.window_length_seconds)),
            "ppg_green": deque(maxlen=int(self.FS["ppg"] * self.window_length_seconds)),
            "ppg_red": deque(maxlen=int(self.FS["ppg"] * self.window_length_seconds)),
            "ppg_ir": deque(maxlen=int(self.FS["ppg"] * self.window_length_seconds)),
            "ax": deque(maxlen=self.FS["imu"] * self.window_length_seconds),
            "ay": deque(maxlen=self.FS["imu"] * self.window_length_seconds),
            "az": deque(maxlen=self.FS["imu"] * self.window_length_seconds),
        }
        
        # Storage for all recorded data (kept for backward compat; no longer filled during recording)
        self.recorded_data = {
            "emg": [], "ecg": [], "temperature": [], "eda": [],
            "ppg_blue": [], "ppg_green": [], "ppg_red": [], "ppg_ir": [],
            "ax": [], "ay": [], "az": []
        }

        # Direct-to-disk recording state
        self._temp_recording_dir = None   # Path: temp folder written to during recording
        self._csv_files = {}              # {channel: (file_handle, csv.writer)}
        self._csv_sample_counts = {}      # {channel: int} samples written so far

        self.data_start_time = None
        self.sample_counts = {
            "emg": 0, "ecg": 0, "temperature": 0, "eda": 0, "ppg": 0, "imu": 0
        }

        # Markers
        self.markers = []
        self.marker_items = {}
        self.next_marker_number = 1
        self.marker_count = 0
        self.rest_marker_count = 0
        
        self.is_connected = False
        self.acquisition_running = False
        self.is_recording = False
        self.kinect_connected = False
        self.kinect_recording = False

        # Set tracking for decoupled recording
        self.kinect_sets = []          # List of dicts with set_number, start_time, end_time, duration
        self.current_set_number = 0    # Counter for the current set
        self.current_set_start = None  # Start time of current Kinect set (relative to data_start_time)
        self.current_set_start_unix = None  # Unix start time of current Kinect set

        self.init_ui()
        self.init_plots()
        self.connect_signals()
        self.init_plot_timer()
        self.update_button_states()

    def init_ui(self):
        """Initializes the main window's user interface."""
        self.setWindowTitle("BioPoint Real-time Monitoring & Kinect Control")
        self.resize(1400, 1000)

        self.central_widget = QtWidgets.QWidget()
        self.setCentralWidget(self.central_widget)

        self.main_layout = QtWidgets.QVBoxLayout()

        # Create Menu Bar
        menu_bar = self.menuBar()
        
        # Connection menu
        connection_menu = menu_bar.addMenu("Connection")
        connect_default_action = QtWidgets.QAction("Connect BioPoint Default", self)
        connect_default_action.triggered.connect(self.connect_default_biopoint)
        connection_menu.addAction(connect_default_action)

        connect_mac_action = QtWidgets.QAction("Connect BioPoint by MAC...", self)
        connect_mac_action.triggered.connect(self.connect_biopoint_mac)
        connection_menu.addAction(connect_mac_action)
        
        connection_menu.addSeparator()
        
        connect_kinect_action = QtWidgets.QAction("Connect to Kinect", self)
        connect_kinect_action.triggered.connect(self.connect_to_kinect)
        connection_menu.addAction(connect_kinect_action)
        
        disconnect_kinect_action = QtWidgets.QAction("Disconnect from Kinect", self)
        disconnect_kinect_action.triggered.connect(self.disconnect_from_kinect)
        connection_menu.addAction(disconnect_kinect_action)
        
        # File menu
        file_menu = menu_bar.addMenu("File")
        
        save_data_action = QtWidgets.QAction("Save Data...", self)
        save_data_action.triggered.connect(self.save_data)
        file_menu.addAction(save_data_action)

        download_memory = QtWidgets.QAction("Download memory...", self)
        download_memory.triggered.connect(self.download_memory)
        file_menu.addAction(download_memory)

        erase_memory = QtWidgets.QAction("Erase memory", self)
        erase_memory.triggered.connect(self.erase_memory)
        file_menu.addAction(erase_memory)
        
        # Markers menu
        markers_menu = menu_bar.addMenu("Markers")
        
        add_marker_action = QtWidgets.QAction("Add Marker (Space)", self)
        add_marker_action.setShortcut("Space")
        add_marker_action.triggered.connect(self.add_marker)
        markers_menu.addAction(add_marker_action)
        
        edit_markers_action = QtWidgets.QAction("Edit Markers...", self)
        edit_markers_action.triggered.connect(self.show_marker_editor)
        markers_menu.addAction(edit_markers_action)
        
        clear_markers_action = QtWidgets.QAction("Clear All Markers", self)
        clear_markers_action.triggered.connect(self.clear_all_markers)
        markers_menu.addAction(clear_markers_action)

        # Create Plot Widgets
        self.emg_plot_widget = pg.PlotWidget(title="EMG")
        self.ecg_plot_widget = pg.PlotWidget(title="ECG")
        self.temperature_plot_widget = pg.PlotWidget(title="Temperature")
        self.eda_plot_widget = pg.PlotWidget(title="EDA")
        self.ppg_plot_widget = pg.PlotWidget(title="PPG")
        self.imu_norm_plot_widget = pg.PlotWidget(title="IMU Norm")
        
        self.plot_widgets = [
            self.emg_plot_widget,
            self.ecg_plot_widget,
            self.temperature_plot_widget,
            self.eda_plot_widget,
            self.ppg_plot_widget,
            self.imu_norm_plot_widget
        ]

        # Create Plot Curves
        self.emg_curve = self.emg_plot_widget.plot(pen='y')
        self.ecg_curve = self.ecg_plot_widget.plot(pen='c')
        self.temperature_curve = self.temperature_plot_widget.plot(pen='m')
        self.eda_curve = self.eda_plot_widget.plot(pen='g')

        self.ppg_blue_curve = self.ppg_plot_widget.plot(pen='b', name="Blue")
        self.ppg_green_curve = self.ppg_plot_widget.plot(pen='g', name="Green")
        self.ppg_red_curve = self.ppg_plot_widget.plot(pen='r', name="Red")
        self.ppg_ir_curve = self.ppg_plot_widget.plot(pen=(255, 255, 255), name="Infrared")

        self.imu_norm_curve = self.imu_norm_plot_widget.plot(pen='m')

        for plot_widget in self.plot_widgets:
            self.main_layout.addWidget(plot_widget)

        # Status bar
        self.status_label           = QtWidgets.QLabel("BioPoint: Disconnected")
        self.recording_label        = QtWidgets.QLabel("BioPoint Recording: OFF")
        self.battery_label          = QtWidgets.QLabel("Battery: --")
        self.kinect_status_label    = QtWidgets.QLabel("Kinect: Disconnected")
        self.kinect_recording_label = QtWidgets.QLabel("Kinect Recording: OFF")
        self.marker_label           = QtWidgets.QLabel("Markers: 0")
        self.set_counter_label      = QtWidgets.QLabel("Sets: 0")

        status_layout = QtWidgets.QHBoxLayout()
        status_layout.addWidget(self.status_label)
        status_layout.addWidget(self.recording_label)
        status_layout.addWidget(self.battery_label)
        status_layout.addWidget(QtWidgets.QLabel("|"))
        status_layout.addWidget(self.kinect_status_label)
        status_layout.addWidget(self.kinect_recording_label)
        status_layout.addWidget(QtWidgets.QLabel("|"))
        status_layout.addWidget(self.set_counter_label)
        status_layout.addWidget(self.marker_label)
        status_layout.addStretch()
        
        self.main_layout.addLayout(status_layout)

        # Create Control Buttons Layout
        self.button_layout = QtWidgets.QHBoxLayout()

        # BioPoint controls
        self.start_button  = QtWidgets.QPushButton("Start BioPoint")
        self.stop_button   = QtWidgets.QPushButton("Stop BioPoint")
        self.record_button = QtWidgets.QPushButton("Start BioPoint Recording")
        
        # Kinect controls
        self.view_camera_button   = QtWidgets.QPushButton("View Camera Stream")
        self.kinect_record_button = QtWidgets.QPushButton("Start Kinect Recording")
        self.record_all_button    = QtWidgets.QPushButton("Start All Recording")

        # Other controls
        self.add_marker_button = QtWidgets.QPushButton("Add Marker (Space)")
        self.disconnect_button = QtWidgets.QPushButton("Disconnect All")
        self.power_off_button  = QtWidgets.QPushButton("Power Off BioPoint")

        self.start_button.clicked.connect(self.start_acquisition)
        self.stop_button.clicked.connect(self.stop_acquisition)
        self.record_button.clicked.connect(self.toggle_recording)
        self.view_camera_button.clicked.connect(self.view_camera_stream)
        self.kinect_record_button.clicked.connect(self.toggle_kinect_recording)
        self.record_all_button.clicked.connect(self.start_recording_all)
        self.add_marker_button.clicked.connect(self.add_marker)
        self.disconnect_button.clicked.connect(self.disconnect_all)
        self.power_off_button.clicked.connect(self.power_off_biopoint)

        self.button_layout.addWidget(self.start_button)
        self.button_layout.addWidget(self.stop_button)
        self.button_layout.addWidget(self.record_button)
        self.button_layout.addWidget(QtWidgets.QLabel("|"))
        self.button_layout.addWidget(self.view_camera_button)
        self.button_layout.addWidget(self.kinect_record_button)
        self.button_layout.addWidget(self.record_all_button)
        self.button_layout.addWidget(QtWidgets.QLabel("|"))
        self.button_layout.addWidget(self.add_marker_button)
        self.button_layout.addWidget(self.disconnect_button)
        self.button_layout.addWidget(self.power_off_button)

        self.main_layout.addLayout(self.button_layout)
        self.central_widget.setLayout(self.main_layout)

    def init_plots(self):
        """Initialize plot settings."""
        self.emg_plot_widget.setLabel('left', "Amplitude", units='mV')
        self.emg_plot_widget.setLabel('bottom', "Time", units='s')
        self.ecg_plot_widget.setLabel('left', "Amplitude", units='mV')
        self.ecg_plot_widget.setLabel('bottom', "Time", units='s')
        self.temperature_plot_widget.setLabel('left', "Temperature", units='°C')
        self.temperature_plot_widget.setLabel('bottom', "Time", units='s')
        self.eda_plot_widget.setLabel('left', "Conductance", units='µS')
        self.eda_plot_widget.setLabel('bottom', "Time", units='s')
        self.ppg_plot_widget.setLabel('left', "Amplitude", units='Arb. Units')
        self.ppg_plot_widget.setLabel('bottom', "Time", units='s')
        self.imu_norm_plot_widget.setLabel('left', "Acceleration", units='g')
        self.imu_norm_plot_widget.setLabel('bottom', "Time", units='s')

        # Disable X autorange (set manually), keep Y autorange for all plots
        for pw in self.plot_widgets:
            pw.enableAutoRange(axis=pg.ViewBox.YAxis)
            pw.disableAutoRange(axis=pg.ViewBox.XAxis)

    def connect_signals(self):
        """Connects signals from workers to slots."""
        self.worker.finished.connect(self.handle_worker_finished)
        self.worker.stopped.connect(self.on_worker_stopped)
        self.worker.connected.connect(self.on_connected_status_changed)
        self.worker.reconnecting.connect(self.on_reconnecting)
        self.worker.battery_updated.connect(self.on_battery_updated)

        # Kinect worker signals
        self.kinect_worker.connected_changed.connect(self.on_kinect_connected_changed)
        self.kinect_worker.recording_status_changed.connect(self.on_kinect_recording_changed)

    def init_plot_timer(self):
        """Initializes the timer for updating the plots."""
        self.plot_timer = QtCore.QTimer()
        self.plot_timer.timeout.connect(self.update_plots)
        self.plot_timer.start(50)
        logging.info("Plot timer started.")

    def keyPressEvent(self, event):
        """Handle keyboard events."""
        if event.key() == QtCore.Qt.Key_Space:
            self.add_marker()
        else:
            super().keyPressEvent(event)

    def connect_to_kinect(self):
        """Connect to Kinect application."""
        logging.info("Connecting to Kinect...")
        QtCore.QMetaObject.invokeMethod(self.kinect_worker, "connect_to_kinect", 
                                      QtCore.Qt.QueuedConnection)

    def disconnect_from_kinect(self):
        """Disconnect from Kinect application."""
        logging.info("Disconnecting from Kinect...")
        
        # Close camera window if open
        if self.camera_window:
            self.camera_window.close()
            self.camera_window = None
        
        QtCore.QMetaObject.invokeMethod(self.kinect_worker, "disconnect_from_kinect", 
                                      QtCore.Qt.QueuedConnection)

    def view_camera_stream(self):
        """Open camera stream window."""
        # Start pipe_streaming_example.exe automatically if the pipe is not ready
        if not self._ensure_streaming_exe_running():
            return

        if not self.kinect_connected:
            # Auto-connect if not connected
            logging.info("Kinect not connected. Connecting...")
            self.connect_to_kinect()

            # Wait a bit for connection
            QtCore.QTimer.singleShot(1000, self._open_camera_stream)
        else:
            self._open_camera_stream()
    
    def _open_camera_stream(self):
        """Helper to open camera stream."""
        if not self.kinect_connected:
            QtWidgets.QMessageBox.warning(self, "Not Connected", 
                                        "Failed to connect to Kinect. Please ensure the C++ application is running.")
            return
        
        if self.camera_window is None:
            self.camera_window = CameraStreamWindow(self.kinect_worker.pipe_handle)
            self.camera_window.closed.connect(self.on_camera_window_closed)
            self.camera_window.show()
            self.camera_window.start_stream()
            self.view_camera_button.setText("Close Camera Stream")
        else:
            self.camera_window.close()
            self.camera_window = None
            self.view_camera_button.setText("View Camera Stream")
    
    def on_camera_window_closed(self):
        """Handle camera window closed."""
        self.camera_window = None
        self.view_camera_button.setText("View Camera Stream")

    def _is_pipe_available(self):
        """Return True if the Kinect named pipe is ready.

        os.path.exists() is unreliable for named pipes on Windows;
        listing the pipe directory is the correct approach.
        """
        try:
            return "mynamedpipe" in os.listdir(r"\\.\pipe")
        except Exception:
            return False

    def _ensure_streaming_exe_running(self):
        """Start pipe_streaming_example.exe if the named pipe is not available.

        Returns True if the pipe is ready (either already was, or EXE started
        successfully within 5 seconds), False on timeout.
        """
        if self._is_pipe_available():
            return True

        logging.info("Kinect named pipe not found. Starting pipe_streaming_example.exe...")
        try:
            subprocess.Popen(
                [PIPE_STREAMING_EXE],
                cwd=os.path.dirname(PIPE_STREAMING_EXE),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception as e:
            logging.error(f"Could not start pipe_streaming_example.exe: {e}")
            QtWidgets.QMessageBox.critical(
                self, "Feil",
                f"Kunne ikke starte Kinect-appen:\n{PIPE_STREAMING_EXE}\n\n{e}"
            )
            return False

        # Poll up to 5 seconds for the pipe to appear
        for _ in range(10):
            time.sleep(0.5)
            if self._is_pipe_available():
                logging.info("pipe_streaming_example.exe started successfully.")
                return True

        logging.error("Timed out waiting for Kinect named pipe after starting EXE.")
        QtWidgets.QMessageBox.warning(
            self, "Tidsavbrudd",
            "Kinect-appen startet, men named pipe ble ikke tilgjengelig innen 5 sekunder.\n"
            "Prøv igjen, eller start pipe_streaming_example.exe manuelt."
        )
        return False

    def toggle_kinect_recording(self):
        """Toggle Kinect recording on/off."""
        # Require BioPoint recording to be active before starting Kinect
        if not self.is_recording and not self.kinect_recording:
            QtWidgets.QMessageBox.warning(self, "Cannot Record Kinect",
                                          "BioPoint recording must be active before starting Kinect recording.\n"
                                          "Start BioPoint recording first.")
            return

        if not self.kinect_connected:
            # Auto-connect if needed
            self.connect_to_kinect()
            QtCore.QTimer.singleShot(1000, self._toggle_kinect_after_connect)
            return
        
        self._do_toggle_kinect()
    
    def _toggle_kinect_after_connect(self):
        """Helper to toggle after auto-connect."""
        if self.kinect_connected:
            self._do_toggle_kinect()
        else:
            QtWidgets.QMessageBox.warning(self, "Not Connected", 
                                        "Failed to connect to Kinect.")
    
    def _do_toggle_kinect(self):
        """Actually toggle Kinect recording with automatic set markers."""
        if self.kinect_recording:
            # STOPPING Kinect recording for current set
            logging.info("Stopping Kinect recording...")
            QtCore.QMetaObject.invokeMethod(self.kinect_worker, "stop_kinect_recording",
                                          QtCore.Qt.QueuedConnection)

            # Record set end time and add automatic marker
            if self.data_start_time is not None and self.current_set_start is not None:
                unix_time = time.time()
                end_time_rel = unix_time - self.data_start_time
                label = f"Set_{self.current_set_number}_End"
                color = 'r'

                self.markers.append((unix_time, end_time_rel, label, color))
                self.add_marker_to_plots(end_time_rel, label, color)
                self.marker_label.setText(f"Markers: {len(self.markers)}")
                logging.info(f"Auto-marker added: {label} at {end_time_rel:.2f}s")
                self._flush_markers_to_disk()

                # Save completed set info
                self.kinect_sets.append({
                    "set_number": self.current_set_number,
                    "start_time": self.current_set_start,
                    "end_time": end_time_rel,
                    "duration": end_time_rel - self.current_set_start,
                    "start_unix_time": self.current_set_start_unix,
                    "end_unix_time": unix_time,
                })
                self.current_set_start = None
                self.current_set_start_unix = None
                self.rest_marker_count = 0  # start å telle rest-markører fra neste set_end
        else:
            # STARTING Kinect recording for a new set
            logging.info("Starting Kinect recording...")
            # Pass path and set number before invoking (current_set_number increments below)
            self.kinect_worker._pending_path = str(self._temp_recording_dir) if self._temp_recording_dir else "."
            self.kinect_worker._pending_set = self.current_set_number + 1
            QtCore.QMetaObject.invokeMethod(self.kinect_worker, "start_kinect_recording",
                                          QtCore.Qt.QueuedConnection)

            # Record set start time and add automatic marker
            self.current_set_number += 1
            self.marker_count = 0
            if self.data_start_time is not None:
                unix_time = time.time()
                start_time_rel = unix_time - self.data_start_time
                self.current_set_start = start_time_rel
                self.current_set_start_unix = unix_time
                label = f"Set:{self.current_set_number}_Start"
                color = 'g'

                self.markers.append((unix_time, start_time_rel, label, color))
                self.add_marker_to_plots(start_time_rel, label, color)
                self.marker_label.setText(f"Markers: {len(self.markers)}")
                logging.info(f"Auto-marker added: {label} at {start_time_rel:.2f}s")
                self._flush_markers_to_disk()


    def _move_kinect_mkv_to(self, dest_dir):
        """Move recording_cxx.mkv and recoring_xx_meta.json from recording folder to biosignal folder with name from 1-"""
        import shutil
        import re
        source_dir = Path(KINECT_MKV_SOURCE)
        dest_dir = Path(dest_dir)

        if not source_dir.exists():
            logging.info(f"No recording_xx.mkv found at {source_dir}; skipping MKV move.")
            return

        dest_dir.mkdir(parents=True, exist_ok=True)

        pattern = re.compile(r"recording_(\d+)(?:_meta)?\.(mkv|json)$")

        matched_files = []

        # Finn relevante filer
        for file in source_dir.iterdir():
            match = pattern.match(file.name)
            if match:
                number = int(match.group(1))
                matched_files.append((number, file))

        if not matched_files:
            logging.info("No matching recording files found.")
            return

        # Find unic numbers and sort
        unique_numbers = sorted({num for num, _ in matched_files})

        # Rename
        renumber_map = {
            old: new for new, old in enumerate(unique_numbers, start=1)
        }

        logging.info(f"Renumber map: {renumber_map}")

        # rename to temp name
        temp_files = []
        for old_number, file in matched_files:
            temp_path = file.with_name(f"temp_{file.name}")
            file.rename(temp_path)
            temp_files.append((old_number, temp_path))

        # New name and move
        for old_number, temp_file in temp_files:
            new_number = renumber_map[old_number]

            if "_meta.json" in temp_file.name:
                new_name = f"recording_{new_number}_meta.json"
            elif temp_file.suffix == ".mkv":
                new_name = f"recording_{new_number}.mkv"
            else:
                continue

            final_path = dest_dir / new_name

            try:
                shutil.move(str(temp_file), str(final_path))
                logging.info(f"Moved and renamed → {final_path.name}")
            except Exception as e:
                logging.error(f"Failed to move {temp_file.name}: {e}")

    def start_recording_all(self):
        """Start/Stop all recording. Starts BioPoint continuous + first Kinect set."""
        if not self.acquisition_running:
            QtWidgets.QMessageBox.warning(self, "Cannot Record",
                                          "BioPoint acquisition must be running to record.")
            return

        if not self.is_recording:
            # Starting: begin BioPoint recording, then start first Kinect set
            self.toggle_recording()        # Start BioPoint continuous recording
            if not self.kinect_recording:
                self.toggle_kinect_recording() # Start Kinect Set 1
        else:
            # Stopping: stop Kinect set if active, then stop BioPoint recording
            if self.kinect_recording:
                self.toggle_kinect_recording()  # Stop current Kinect set
            self.toggle_recording()             # Stop BioPoint continuous recording

    def on_kinect_connected_changed(self, connected):
        """Handle Kinect connection status change."""
        self.kinect_connected = connected
        if connected:
            self.kinect_status_label.setText("Kinect: Connected")
            self.kinect_status_label.setStyleSheet("color: green; font-weight: bold;")
        else:
            self.kinect_status_label.setText("Kinect: Disconnected")
            self.kinect_status_label.setStyleSheet("")
            self.kinect_recording = False
            self.kinect_recording_label.setText("Kinect Recording: OFF")
            self.kinect_recording_label.setStyleSheet("")
            
            # Close camera window if open
            if self.camera_window:
                self.camera_window.close()
                self.camera_window = None
        
        self.update_button_states()

    def on_kinect_recording_changed(self, recording):
        """Handle Kinect recording status change."""
        self.kinect_recording = recording
        if recording:
            self.kinect_recording_label.setText("Kinect Recording: ON")
            self.kinect_recording_label.setStyleSheet("color: red; font-weight: bold;")
            self.kinect_record_button.setText("Stop Kinect Recording")
            self.record_all_button.setText("Stop All Recording")
            self.set_counter_label.setText(f"Set {self.current_set_number} (recording...)")
            self.set_counter_label.setStyleSheet("color: red; font-weight: bold;")
        else:
            self.kinect_recording_label.setText("Kinect Recording: OFF")
            self.kinect_recording_label.setStyleSheet("")
            self.kinect_record_button.setText("Start Kinect Recording")
            if not self.is_recording:
                self.record_all_button.setText("Start All Recording")
            self.set_counter_label.setText(f"Sets: {len(self.kinect_sets)}")
            self.set_counter_label.setStyleSheet("")

    def disconnect_all(self):
        """Disconnect from all devices."""
        #self.stop_acquisition()
        #time.sleep(0.5)  # Give some time to stop acquisition
        #self.disconnect_biopoint()
        #self.disconnect_from_kinect()
        self.stop_acquisition()
        QtCore.QTimer.singleShot(500, lambda: (
        self.disconnect_biopoint(),
        self.disconnect_from_kinect()
        ))

    def add_marker(self):
        """Add a marker at the current time position."""
        if not self.acquisition_running or self.data_start_time is None:
            QtWidgets.QMessageBox.warning(self, "Cannot Add Marker",
                                        "Data acquisition must be running to add markers.")
            return

        current_time = time.time() - self.data_start_time
        unix_time = time.time()

        if self.kinect_recording:
            self.marker_count += 1
            label = f"Set:{self.current_set_number}_Rep:{self.marker_count}"
            color = 'b'
        else:
            self.rest_marker_count += 1
            label = f"Rest:{self.rest_marker_count}"
            color = 'y'

        self.markers.append((unix_time, current_time, label, color))
        self._flush_markers_to_disk()
        self.add_marker_to_plots(current_time, label, color)
        self.marker_label.setText(f"Markers: {len(self.markers)}")

        logging.info(f"Marker added: {label} at {current_time:.2f}s (unix: {unix_time:.2f})")

    def add_marker_to_plots(self, time_pos, label, color):
        """Add visual marker to all plot widgets."""
        if label not in self.marker_items:
            self.marker_items[label] = []

        for plot_widget in self.plot_widgets:
            marker = MarkerItem(time_pos, label, color, movable=True)
            plot_widget.addItem(marker, ignoreBounds=True)
            plot_widget.addItem(marker.text_label, ignoreBounds=True)
            self.marker_items[label].append(marker)
            marker.sigPositionChanged.connect(lambda m=marker, l=label: self.on_marker_moved(m, l))

    def on_marker_moved(self, marker, label):
        """Handle when a marker is moved."""
        new_time = marker.value()

        for i, (unix_t, rel_time, lbl, color) in enumerate(self.markers):
            if lbl == label:
                self.markers[i] = (unix_t, new_time, lbl, color)
                break

        if label in self.marker_items:
            for m in self.marker_items[label]:
                if m != marker:
                    m.setValue(new_time)
                m.update_label_position()
        self._flush_markers_to_disk()

    def _flush_markers_to_disk(self):
        """Write current markers to markers.json in the temp recording folder (crash-safe)."""
        if self._temp_recording_dir is None or not self._temp_recording_dir.exists():
            return
        try:
            offset = getattr(self, 'recording_start_offset', 0)
            marker_list = [
                {"unix_time": u, "time": t - offset, "label": l, "color": c}
                for u, t, l, c in self.markers
            ]
            with open(self._temp_recording_dir / "markers.json", 'w') as f:
                json.dump({"markers": marker_list, "total_markers": len(marker_list)}, f, indent=2)
        except Exception as e:
            logging.error(f"Failed to flush markers to disk: {e}")

    def show_marker_editor(self):
        """Show dialog to edit or delete markers."""
        if not self.markers:
            QtWidgets.QMessageBox.information(self, "No Markers", "No markers to edit.")
            return
        
        dialog = MarkerEditorDialog(self.markers, self)
        if dialog.exec_() == QtWidgets.QDialog.Accepted:
            self.markers = dialog.get_markers()
            self.clear_marker_visuals()
            self._flush_markers_to_disk()
            for unix_t, time_pos, label, color in self.markers:
                self.add_marker_to_plots(time_pos, label, color)
            
            self.marker_label.setText(f"Markers: {len(self.markers)}")

    def clear_marker_visuals(self):
        """Remove all visual markers from plots."""
        for label, marker_list in self.marker_items.items():
            for marker in marker_list:
                for plot_widget in self.plot_widgets:
                    plot_widget.removeItem(marker)
                    plot_widget.removeItem(marker.text_label)
        self.marker_items.clear()

    def clear_all_markers(self):
        """Clear all markers."""
        reply = QtWidgets.QMessageBox.question(self, 'Clear Markers', 
                                               "Are you sure you want to clear all markers?",
                                               QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                                               QtWidgets.QMessageBox.No)
        if reply == QtWidgets.QMessageBox.Yes:
            self.markers.clear()
            self.clear_marker_visuals()
            self.marker_label.setText("Markers: 0")
            logging.info("All markers cleared.")

    def toggle_recording(self):
        """Toggle BioPoint recording on/off."""
        if not self.acquisition_running:
            QtWidgets.QMessageBox.warning(self, "Cannot Record", 
                                        "Data acquisition must be running to record.")
            return
        
        if self.is_recording:
            # Auto-stop Kinect if still recording
            if self.kinect_recording:
                logging.warning("BioPoint recording stopped while Kinect set is active. Stopping Kinect.")
                self._do_toggle_kinect()
            
            duration = time.time() - self.recording_start_time if hasattr(self, 'recording_start_time') else 0

            # Flush and close all open CSV file handles
            for channel, (f, _) in self._csv_files.items():
                try:
                    f.flush()
                    f.close()
                except Exception as e:
                    logging.error(f"Error closing {channel} CSV: {e}")
            self._csv_files = {}
            logging.info(f"Recording files closed: {self._temp_recording_dir}")

            self.is_recording = False
            self.record_button.setText("Start BioPoint Recording")
            if not self.kinect_recording:
                self.record_all_button.setText("Start All Recording")
            self.recording_label.setText("BioPoint Recording: OFF")
            self.recording_label.setStyleSheet("")
            logging.info(f"BioPoint recording stopped. Duration: {duration:.1f} seconds, Sets: {len(self.kinect_sets)}")
        else:
            for key in self.recorded_data:
                self.recorded_data[key].clear()

            # Discard any pre-recording packets from the lossless queue
            with self.worker._record_queue.mutex:
                self.worker._record_queue.queue.clear()

            self.recording_start_time = time.time()
            self.recording_start_unix_time = self.recording_start_time
            self.recording_start_offset = self.recording_start_time - self.data_start_time if self.data_start_time is not None else 0.0
            self.recording_start_sample = self.sample_counts["ecg"]
            self.is_recording = True

            # Open CSV file handles for direct-to-disk recording
            try:
                temp_base = Path(__file__).resolve().parent.parent / "memory_data"
                temp_base.mkdir(exist_ok=True)
                temp_ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                self._temp_recording_dir = temp_base / f"recording_temp_{temp_ts}"
                self._temp_recording_dir.mkdir()
                channel_fs = {
                    'emg': self.FS['emg'], 'ecg': self.FS['ecg'],
                    'eda': self.FS['eda'], 'temperature': self.FS['temperature'],
                    'ppg_blue': self.FS['ppg'], 'ppg_green': self.FS['ppg'],
                    'ppg_red': self.FS['ppg'], 'ppg_ir': self.FS['ppg'],
                    'ax': self.FS['imu'], 'ay': self.FS['imu'], 'az': self.FS['imu'],
                }
                self._csv_files = {}
                self._csv_sample_counts = {ch: 0 for ch in channel_fs}
                for channel, fs in channel_fs.items():
                    f = open(self._temp_recording_dir / f"{channel}.csv", 'w', newline='', buffering=65536)
                    writer = csv.writer(f)
                    writer.writerow(["timestamp", channel])
                    self._csv_files[channel] = (f, writer)
                logging.info(f"Recording to temp folder: {self._temp_recording_dir}")
            except Exception as e:
                logging.error(f"Failed to open recording files: {e}", exc_info=True)

            #Clear the markers before new recording
            self.markers.clear()
            self.clear_marker_visuals()
            # Reset set tracking for new recording session
            self.kinect_sets = []
            self.current_set_number = 0
            self.current_set_start = None
            self.set_counter_label.setText("Sets: 0")
            self.set_counter_label.setStyleSheet("")

            self.record_button.setText("Stop BioPoint Recording")
            self.record_all_button.setText("Stop All Recording")
            self.recording_label.setText("BioPoint Recording: ON")
            self.recording_label.setStyleSheet("color: red; font-weight: bold;")
            logging.info(f"BioPoint recording started at {datetime.now().strftime('%H:%M:%S')}")

    def handle_data(self, data):
        """Handles incoming data from the SifiBridgeWorker."""
        timestamp = time.time()
        if self.data_start_time is None:
            self.data_start_time = timestamp

        # EMG data
        if data.get('packet_type') == 'emg' and 'data' in data and isinstance(data['data'], dict) and 'emg' in data['data']:
            emg_data = data['data']['emg']
            self.data_buffers["emg"].extend(emg_data)
            self.sample_counts["emg"] += len(emg_data)

        # ECG data (inverted for display; raw recording handled by _record_data)
        elif data.get('packet_type') == 'ecg' and 'data' in data and isinstance(data['data'], dict) and 'ecg' in data['data']:
            raw_ecg = [v for v in data['data']['ecg'] if v is not None]
            ecg_display = [-val for val in raw_ecg]
            self.data_buffers["ecg"].extend(ecg_display)
            self.sample_counts["ecg"] += len(raw_ecg)

        # Temperature data
        elif data.get('packet_type') == 'temperature' and 'data' in data and isinstance(data['data'], dict) and 'temperature' in data['data']:
            temp_data = data['data']['temperature']
            self.data_buffers["temperature"].extend(temp_data)
            self.sample_counts["temperature"] += len(temp_data)

        # EDA data
        elif data.get('packet_type') == 'eda' and 'data' in data and isinstance(data['data'], dict) and 'eda' in data['data']:
            eda_data = data['data']['eda']
            self.data_buffers["eda"].extend(eda_data)
            self.sample_counts["eda"] += len(eda_data)

        # PPG data
        elif data.get('packet_type') == 'ppg' and 'data' in data and isinstance(data['data'], dict):
            ppg_data = data['data']
            num_samples_ppg = max(len(ppg_data.get(key, [])) for key in ['b', 'g', 'r', 'ir'])
            self.sample_counts["ppg"] += num_samples_ppg

            for key, buffer_key in zip(['b', 'g', 'r', 'ir'], ['ppg_blue', 'ppg_green', 'ppg_red', 'ppg_ir']):
                if key in ppg_data:
                    self.data_buffers[buffer_key].extend(ppg_data[key])

        # IMU data
        elif data.get('packet_type') == 'imu' and 'data' in data and isinstance(data['data'], dict):
            imu_data = data['data']
            num_samples_imu = max(len(imu_data.get(key, [])) for key in ['ax', 'ay', 'az'])
            self.sample_counts["imu"] += num_samples_imu

            for key in ['ax', 'ay', 'az']:
                if key in imu_data:
                    self.data_buffers[key].extend(imu_data[key])

    def _record_data(self, data):
        """Write packet samples directly to open CSV file handles (no memory accumulation).
        Called from the lossless _record_queue path. Publisher CSV in memory_data/ is the fallback."""
        if not self._csv_files:
            return
        ptype = data.get('packet_type')
        d = data.get('data', {})
        if not isinstance(d, dict):
            return

        def _write(channel, values):
            entry = self._csv_files.get(channel)
            if not entry or not values:
                return
            _, writer = entry
            idx = self._csv_sample_counts[channel]
            fs = self._get_channel_fs(channel)
            t0 = self.recording_start_unix_time
            writer.writerows([[round(t0 + (idx + i) / fs, 6), val] for i, val in enumerate(values)])
            self._csv_sample_counts[channel] += len(values)

        if ptype == 'emg' and 'emg' in d:
            _write('emg', d['emg'])
        elif ptype == 'ecg' and 'ecg' in d:
            _write('ecg', d['ecg'])  # raw (not display-inverted)
        elif ptype == 'eda' and 'eda' in d:
            _write('eda', d['eda'])
        elif ptype == 'temperature' and 'temperature' in d:
            _write('temperature', d['temperature'])
        elif ptype == 'ppg':
            for key, ch in zip(['b', 'g', 'r', 'ir'], ['ppg_blue', 'ppg_green', 'ppg_red', 'ppg_ir']):
                if key in d:
                    _write(ch, d[key])
        elif ptype == 'imu':
            for key in ['ax', 'ay', 'az']:
                if key in d:
                    _write(key, d[key])

    def update_plots(self):
        """Updates the plots with the latest data."""
        # Drain display queue (lossy — drops when full, only for plotting)
        try:
            while True:
                data = self.worker._data_queue.get_nowait()
                self.handle_data(data)
        except queue.Empty:
            pass

        # Drain recording queue (lossless — never drops, publisher CSV is fallback)
        try:
            while True:
                data = self.worker._record_queue.get_nowait()
                if self.is_recording:
                    self._record_data(data)
        except queue.Empty:
            pass

        if self.data_start_time is None:
            return

        window_len = self.window_length_seconds
        max_pts = self.MAX_DISPLAY_POINTS

        def update_plot(curve, data_buffer, plot_widget, fs, sample_count):
            if data_buffer:
                data_array = np.array(data_buffer, dtype=np.float64)
                num_points = len(data_array)

                if num_points > 0:
                    max_time = sample_count / fs
                    min_time = max(0, max_time - (num_points / fs))
                    time_vector = np.linspace(min_time, max_time, num_points)

                    # Downsample for display performance
                    if num_points > max_pts:
                        step = num_points // max_pts
                        data_array = data_array[::step]
                        time_vector = time_vector[::step]

                    curve.setData(time_vector, data_array)
                    plot_widget.setXRange(max_time - window_len, max_time, padding=0)
            else:
                curve.clear()

        update_plot(self.emg_curve, self.data_buffers["emg"], self.emg_plot_widget, self.FS["emg"], self.sample_counts["emg"])
        update_plot(self.ecg_curve, self.data_buffers["ecg"], self.ecg_plot_widget, self.FS["ecg"], self.sample_counts["ecg"])
        update_plot(self.temperature_curve, self.data_buffers["temperature"], self.temperature_plot_widget, self.FS["temperature"], self.sample_counts["temperature"])
        update_plot(self.eda_curve, self.data_buffers["eda"], self.eda_plot_widget, self.FS["eda"], self.sample_counts["eda"])

        # PPG Plot
        ppg_lengths = {color: len(self.data_buffers[f"ppg_{color}"]) for color in ["blue", "green", "red", "ir"]}
        max_ppg_len = max(ppg_lengths.values())

        if max_ppg_len > 0:
            max_time_ppg = self.sample_counts["ppg"] / self.FS["ppg"]
            min_time_ppg = max(0, max_time_ppg - (max_ppg_len / self.FS["ppg"]))
            time_ppg = np.linspace(min_time_ppg, max_time_ppg, max_ppg_len)

            for color in ["blue", "green", "red", "ir"]:
                data_len = ppg_lengths[color]
                curve = getattr(self, f"ppg_{color}_curve")

                if data_len > 0:
                    buffer_array = np.array(self.data_buffers[f"ppg_{color}"], dtype=np.float64)
                    curve.setData(time_ppg[-data_len:], buffer_array)
            self.ppg_plot_widget.setXRange(max_time_ppg - window_len, max_time_ppg, padding=0)
        else:
            for color in ["blue", "green", "red", "ir"]:
                getattr(self, f"ppg_{color}_curve").clear()

        # IMU Plot
        imu_len = len(self.data_buffers["ax"])
        if imu_len > 0:
            max_time_imu = self.sample_counts["imu"] / self.FS["imu"]
            min_time_imu = max(0, max_time_imu - (imu_len / self.FS["imu"]))
            time_imu = np.linspace(min_time_imu, max_time_imu, imu_len)

            imu_ax_data = np.array(self.data_buffers["ax"], dtype=np.float64)
            imu_ay_data = np.array(self.data_buffers["ay"], dtype=np.float64)
            imu_az_data = np.array(self.data_buffers["az"], dtype=np.float64)

            min_len = min(len(imu_ax_data), len(imu_ay_data), len(imu_az_data))
            imu_data = np.column_stack([imu_ax_data[:min_len], imu_ay_data[:min_len], imu_az_data[:min_len]])

            norm_data_ms2 = np.linalg.norm(imu_data, axis=1)
            norm_data_g = np.clip(norm_data_ms2 / 9.80665 - 1.0, -5.0, 20.0)

            self.imu_norm_curve.setData(time_imu[:min_len], norm_data_g)
            self.imu_norm_plot_widget.setXRange(max_time_imu - window_len, max_time_imu, padding=0)
        else:
            self.imu_norm_curve.clear()

    def _get_channel_fs(self, channel):
        """Returns the sampling rate for a given channel name."""
        if channel in self.FS:
            return self.FS[channel]
        if channel.startswith("ppg"):
            return self.FS["ppg"]
        if channel in ["ax", "ay", "az"]:
            return self.FS["imu"]
        return 1

    def _get_next_recording_folder(self, base_dir):
        """Find next recording folder (recording_001, recording_002, ...)"""
        base = Path(base_dir)
        base.mkdir(exist_ok=True)

        i = 1
        while True:
            folder = base / f"recording_{i:03d}"
            if not folder.exists():
                folder.mkdir()
                return folder
            i += 1
    



    def choose_recording_folder(self):
        """Open folder dialog and return the selected path, or None."""
        import os

        try:
            script_dir = Path(__file__).resolve().parent
        except NameError:
            script_dir = Path.cwd()

        folder_path = QtWidgets.QFileDialog.getExistingDirectory(
            parent=self,
            caption="Velg mappe for opptakene",
            directory=str(script_dir),
            options=(
                QtWidgets.QFileDialog.DontUseNativeDialog |
                QtWidgets.QFileDialog.ShowDirsOnly
            )
        )
        if folder_path:
            selected = Path(folder_path)
            try:
                selected.mkdir(parents=True, exist_ok=True)
                if selected.is_dir() and os.access(selected, os.W_OK):
                    logging.info(f"Selected folder: {selected}")
                    return selected
                else:
                    QtWidgets.QMessageBox.warning(
                        self, "Folder Error", "Folder is not available or not writable."
                    )
            except Exception as e:
                QtWidgets.QMessageBox.critical(
                    self, "Folder Error", f"Could not use folder:\n{str(e)}"
                )
        return None

    def save_data(self):
        """Move temp recording folder to chosen location and write metadata + markers."""
        import shutil

        if self.is_recording:
            QtWidgets.QMessageBox.warning(self, "Still Recording", "Stop recording before saving.")
            return

        if self._temp_recording_dir is None or not self._temp_recording_dir.exists():
            QtWidgets.QMessageBox.warning(self, "No Data", "No recording data found.")
            return

        base_dir = self.choose_recording_folder()
        if base_dir is None:
            base_dir = Path(__file__).resolve().parent / "BioPointRecordings"
            base_dir.mkdir(parents=True, exist_ok=True)
            logging.info(f"Saving to: {base_dir}")

        timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")

        try:
            # Find next available recording_NNN name and rename temp folder to it
            base_dir.mkdir(parents=True, exist_ok=True)
            i = 1
            while (base_dir / f"recording_{i:03d}").exists():
                i += 1
            recording_dir = base_dir / f"recording_{i:03d}"
            shutil.move(str(self._temp_recording_dir), str(recording_dir))
            self._temp_recording_dir = None
            logging.info(f"Moved recording to {recording_dir}")

            # Move Kinect recording.mkv (C++ writes it when STOP_RECORDING is processed)
            self._move_kinect_mkv_to(recording_dir)

            # Save metadata
            adjusted_sets = []
            for s in self.kinect_sets:
                adjusted = s.copy()
                if hasattr(self, 'recording_start_offset'):
                    adjusted["start_time"] = s["start_time"] - self.recording_start_offset
                    adjusted["end_time"] = s["end_time"] - self.recording_start_offset
                    adjusted["duration"] = adjusted["end_time"] - adjusted["start_time"]
                adjusted_sets.append(adjusted)

            metadata = {
                "timestamp": timestamp_str,
                "recording_start": datetime.fromtimestamp(
                    self.recording_start_time).strftime('%Y-%m-%d %H:%M:%S')
                    if hasattr(self, 'recording_start_time') else "Unknown",
                "recording_start_unix_time": getattr(self, 'recording_start_unix_time', None),
                "data_start_unix_time": self.data_start_time,
                "sampling_rates": self.FS,
                "total_samples": {k: v for k, v in self._csv_sample_counts.items() if v > 0},
                "duration_seconds": {
                    k: v / self._get_channel_fs(k)
                    for k, v in self._csv_sample_counts.items() if v > 0
                },
                "kinect_sets": adjusted_sets,
                "total_kinect_sets": len(adjusted_sets),
                "recording_mode": "continuous_biosignal_with_kinect_sets"
            }

            # List any Kinect video files that were moved into the recording folder
            video_files = sorted([f.name for f in recording_dir.glob("*.mkv")])
            metadata["kinect_videos"] = video_files

            with open(recording_dir / "metadata.json", 'w') as f:
                json.dump(metadata, f, indent=2)
            logging.info(f"Saved metadata to {recording_dir / 'metadata.json'}")

            # Save markers
            marker_list = [
                {
                    "unix_time": unix_t,
                    "time": rel_time - self.recording_start_offset
                    if hasattr(self, "recording_start_offset") else rel_time,
                    "label": label,
                    "color": color
                }
                for unix_t, rel_time, label, color in self.markers
            ] if self.markers else []

            with open(recording_dir / "markers.json", 'w') as f:
                json.dump({"markers": marker_list, "total_markers": len(marker_list)}, f, indent=2)
            logging.info(f"Saved markers to {recording_dir / 'markers.json'}")

            video_msg = f"\nVideoer: {', '.join(video_files)}" if video_files else ""
            QtWidgets.QMessageBox.information(self, "Lagret", f"Alt lagret til:\n{recording_dir}{video_msg}")

        except Exception as e:
            logging.error(f"Error saving data: {e}", exc_info=True)
            QtWidgets.QMessageBox.critical(self, "Error", f"Error saving data: {e}")
    
    def download_memory(self):
        QtCore.QMetaObject.invokeMethod(self.worker, "download_memory", QtCore.Qt.QueuedConnection)
        print("NB! Memory is not erased, erase memory if necesarry")
        return
    def erase_memory(self):
        reply = QtWidgets.QMessageBox.question(self, 'Erase Memory',
                                               "Are you sure you want to Erase memory off the BioPoint?",
                                               QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                                               QtWidgets.QMessageBox.No)
        if reply == QtWidgets.QMessageBox.Yes:
            QtCore.QMetaObject.invokeMethod(self.worker, "erase_memory", QtCore.Qt.QueuedConnection)
            print("Memory erased!")
        return

    def handle_worker_finished(self):
        """Handles the 'finished' signal from the worker."""
        logging.info("Worker finished.")

    def on_worker_stopped(self):
        """Handles the 'stopped' signal from the worker."""
        logging.info("Acquisition stopped.")
        # Auto-stop Kinect if still recording
        if self.kinect_recording:
            logging.warning("Acquisition stopped while Kinect recording. Stopping Kinect.")
            self._do_toggle_kinect()
        self.acquisition_running = False
        self.is_recording = False
        self.record_button.setText("Start BioPoint Recording")
        self.recording_label.setText("BioPoint Recording: OFF")
        self.recording_label.setStyleSheet("")
        self.update_button_states()

    def closeEvent(self, event):
        """Handles the window close event."""
        logging.info("Closing application...")

        # Close camera window
        if self.camera_window:
            self.camera_window.close()

        #self.worker.stop_acquisition()
        #self.worker.disconnect_bridge()
        QtCore.QMetaObject.invokeMethod(self.worker, "stop_acquisition", QtCore.Qt.QueuedConnection)
        QtCore.QMetaObject.invokeMethod(self.worker, "disconnect_bridge", QtCore.Qt.QueuedConnection)

        self.disconnect_from_kinect()
        self.plot_timer.stop()

        if hasattr(self.worker, 'thread') and self.worker.thread() is not None:
            self.worker.thread().quit()
            self.worker.thread().wait()

        if hasattr(self.kinect_worker, 'thread') and self.kinect_worker.thread() is not None:
            self.kinect_worker.thread().quit()
            self.kinect_worker.thread().wait()

        self.worker.deleteLater()
        self.kinect_worker.deleteLater()
        event.accept()

    def connect_default_biopoint(self):
        """Initiates connection to BioPoint using default method."""
        logging.info("Connecting to BioPoint (default)...")
        QtCore.QMetaObject.invokeMethod(self.worker, "connect_default", QtCore.Qt.QueuedConnection)

    def connect_biopoint_mac(self):
        """Gets MAC address from user and initiates connection."""
        mac_address, ok = QtWidgets.QInputDialog.getText(self, "Connect by MAC Address",
                                                         "Enter BioPoint MAC Address:")
        if ok and mac_address:
            logging.info(f"Connecting to BioPoint (MAC: {mac_address})...")
            QtCore.QMetaObject.invokeMethod(self.worker, "connect_mac_address",
                                          QtCore.Qt.QueuedConnection,
                                          QtCore.Q_ARG(str, mac_address))

    def start_acquisition(self):
        """Starts data acquisition."""
        if self.is_connected and not self.acquisition_running:
            logging.info("Starting data acquisition...")

            self.data_start_time = None
            for buffer in self.data_buffers.values():
                buffer.clear()
            for key in self.sample_counts:
                self.sample_counts[key] = 0

            for key in self.recorded_data:
                self.recorded_data[key].clear()

            self.acquisition_running = True
            QtCore.QMetaObject.invokeMethod(self.worker, "start_acquisition", QtCore.Qt.QueuedConnection)
            self.update_button_states()
        elif not self.is_connected:
            QtWidgets.QMessageBox.warning(self, "Not Connected", "Please connect to BioPoint first.")

    def stop_acquisition(self):
        """Stops data acquisition."""
        if self.acquisition_running:
            # Stop BioPoint recording first if active (flushes/closes CSV files properly)
            if self.is_recording:
                self.toggle_recording()
            logging.info("Stopping data acquisition...")
            self.worker.running = False
            QtCore.QMetaObject.invokeMethod(self.worker, "stop_acquisition", QtCore.Qt.QueuedConnection)
            self.acquisition_running = False
            self.update_button_states()

    def disconnect_biopoint(self):
        """Disconnects from BioPoint."""
        logging.info("Disconnecting from BioPoint...")
        QtCore.QMetaObject.invokeMethod(self.worker, "disconnect_bridge", QtCore.Qt.QueuedConnection)

    def power_off_biopoint(self):
        """Sends power off command to BioPoint."""
        reply = QtWidgets.QMessageBox.question(self, 'Power Off',
                                               "Are you sure you want to power off the BioPoint?",
                                               QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                                               QtWidgets.QMessageBox.No)
        if reply == QtWidgets.QMessageBox.Yes:
            logging.info("Powering off BioPoint...")
            QtCore.QMetaObject.invokeMethod(self.worker, "power_off_device", QtCore.Qt.QueuedConnection)

    def on_connected_status_changed(self, connected):
        """Handles changes in the BioPoint connection status."""
        self.is_connected = connected
        self.update_button_states()

        if connected:
            self.status_label.setText("BioPoint: Connected")
            self.status_label.setStyleSheet("color: green; font-weight: bold;")

            self.data_start_time = None
            for buffer in self.data_buffers.values():
                buffer.clear()
            for key in self.sample_counts:
                self.sample_counts[key] = 0
            for key in self.recorded_data:
                self.recorded_data[key].clear()
        else:
            self.status_label.setText("BioPoint: Disconnected")
            self.status_label.setStyleSheet("")
            self.battery_label.setText("Battery: --")
            self.battery_label.setStyleSheet("")

    def on_reconnecting(self):
        """Called when the worker detects a disconnect and starts reconnecting."""
        self.status_label.setText("BioPoint: Reconnecting...")
        self.status_label.setStyleSheet("color: orange; font-weight: bold;")
        logging.warning("UI: BioPoint reconnecting...")

    def on_battery_updated(self, percent):
        """Updates the battery label with colour coding."""
        self.battery_label.setText(f"Battery: {percent}%")
        if percent >= 50:
            self.battery_label.setStyleSheet("color: green;")
        elif percent >= 20:
            self.battery_label.setStyleSheet("color: orange;")
        else:
            self.battery_label.setStyleSheet("color: red; font-weight: bold;")

    def update_button_states(self):
        """Updates the enabled/disabled state of buttons."""
        self.start_button.setEnabled(self.is_connected and not self.acquisition_running)
        self.stop_button.setEnabled(self.is_connected and self.acquisition_running)
        self.record_button.setEnabled(self.is_connected and self.acquisition_running)
        self.add_marker_button.setEnabled(self.acquisition_running)
        self.power_off_button.setEnabled(self.is_connected)

        # Kinect buttons
        self.view_camera_button.setEnabled(True)
        # Kinect record: enabled when BioPoint is recording, or when Kinect is already recording (to allow stopping)
        #self.kinect_record_button.setEnabled(self.is_recording or self.kinect_recording)
        self.kinect_record_button.setEnabled(self.kinect_connected)
        self.record_all_button.setEnabled(self.is_connected and self.acquisition_running)