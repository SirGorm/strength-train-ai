import sys
import time
from collections import deque
import logging
import numpy as np
import pyqtgraph as pg
from PyQt5 import QtCore, QtWidgets
import sifi_bridge_py as sbp

# Configure logging to output to the console
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s',
                    handlers=[logging.StreamHandler(sys.stdout)])


class SifiBridgeWorker(QtCore.QObject):
    """
    Worker class for handling data acquisition from the SifiBridge device in a separate thread.
    This separation prevents the GUI from freezing during data acquisition.
    """

    data_received = QtCore.pyqtSignal(dict)  # Signal emitted when new data is received
    finished = QtCore.pyqtSignal()  # Signal emitted when the worker finishes
    stopped = QtCore.pyqtSignal()  # Signal emitted when data acquisition stops
    connected = QtCore.pyqtSignal(bool)  # Signal emitted when connection status changes

    def __init__(self, device_type=sbp.DeviceType.BIOPOINT_V1_3):
        """
        Initializes the SifiBridgeWorker.

        :param device_type: The type of SifiBridge device (default: BioPoint V1.3).
        """
        super().__init__()
        self.sb = sbp.SifiBridge()  # Instance of the SifiBridge class
        self.device_type = device_type  # Type of the device
        self.running = False  # Flag indicating if data acquisition is running
        self.is_connected = False  # Flag indicating if the device is connected

    @QtCore.pyqtSlot()
    def connect_default(self):
        """Attempts to connect to the BioPoint device using the default method."""
        self.connect_bridge()  # Call the connect_bridge method without a MAC address

    @QtCore.pyqtSlot(str)
    def connect_mac_address(self, mac_address):
        """Attempts to connect to the BioPoint device using a specified MAC address."""
        self.connect_bridge(mac_address=mac_address)  # Call connect_bridge with the provided MAC address

    def connect_bridge(self, mac_address=None):
        """
        Establishes a connection to the SifiBridge device.

        :param mac_address: The MAC address of the device (optional). If None, uses the default method.
        :return: True if connection is successful, False otherwise.
        """
        while not self.is_connected:  # Keep trying to connect until successful
            try:
                if mac_address:
                    success = self.sb.connect(self.device_type, address=mac_address)  # Connect with MAC address
                else:
                    success = self.sb.connect(self.device_type)  # Connect using default method

                if success:
                    logging.info(f"SifiBridge connected (MAC: {mac_address if mac_address else 'Default'})")
                    self.is_connected = True
                    self.connected.emit(True)  # Emit signal indicating connection
                    return True

                logging.warning(
                    f"Failed to connect (MAC: {mac_address if mac_address else 'Default'}). Retrying...")

            except Exception as e:  # Handle any connection errors
                logging.error(f"Connection error: {e}", exc_info=True)  # Log the error with traceback

            time.sleep(1)  # Wait 1 second before retrying

        return False  # This line should not be reached due to the while loop

    def configure_bridge(self):
        """Configures the SifiBridge device to stream the desired data channels."""
        try:
            self.sb.configure_sensors(ecg=True, emg=True, eda=True, imu=True, ppg=True)  # Enable desired channels
            self.sb.set_ble_power(sbp.BleTxPower.HIGH)
            self.sb.set_filters(True)
            
            logging.info("SifiBridge channels configured.")
            return True
        except Exception as e:
            logging.error(f"Configuration error: {e}", exc_info=True)
            return False

    @QtCore.pyqtSlot()
    def start_acquisition(self):
        """Starts the data acquisition process."""
        if not self.is_connected:
            logging.warning("Cannot start acquisition: Not connected.")
            return

        if not self.configure_bridge():
            return  # Return if configuration fails

        self.running = True  # Set the running flag to True
        try:
            self.sb.start()  # Start data acquisition
            logging.info("DataForVideo acquisition started.")
            self.acquire_data()  # Start the data acquisition loop
        except Exception as e:
            logging.error(f"Acquisition error: {e}", exc_info=True)
        finally:
            self.stopped.emit()  # Emit the stopped signal even if an error occurs

    def acquire_data(self):
        """
        Continuously acquires data from the SifiBridge device until stopped.
        This method runs in a separate thread to prevent blocking the GUI.
        """

        while self.running:  # Loop while acquisition is running
            try:
                data = self.sb.get_data()  # Get data from the device
                if data:
                    self.data_received.emit(data)  # Emit the received data

                QtWidgets.QApplication.processEvents()  # Process Qt events to keep GUI responsive
                time.sleep(0.005)  # Short delay to reduce CPU usage

            except Exception as e:  # Handle potential errors during acquisition
                logging.error(f"DataForVideo acquisition error: {e}", exc_info=True)
                self.running = False  # Stop the loop if an error occurs
                break  # Exit the loop immediately after setting self.running to False

        logging.info("DataForVideo acquisition loop finished.")

    @QtCore.pyqtSlot()
    def stop_acquisition(self):
        """Stops the data acquisition process."""
        logging.info("Stopping data acquisition...")
        self.running = False  # Set running flag to False to stop the acquisition loop
        try:
            self.sb.stop()  # Stop the SifiBridge device
            logging.info("DataForVideo acquisition stopped.")

        except Exception as e:
            logging.error(f"Error stopping acquisition: {e}", exc_info=True)

    @QtCore.pyqtSlot()
    def disconnect_bridge(self):
        """Disconnects from the SifiBridge device."""
        if self.is_connected:  # Check if connected before disconnecting
            try:
                logging.info("Disconnecting SifiBridge...")
                self.sb.disconnect()  # Disconnect from the device
                self.is_connected = False  # Update connection status
                self.connected.emit(False)  # Emit signal indicating disconnection
                logging.info("SifiBridge disconnected.")
            except Exception as e:  # Handle disconnection errors
                logging.error(f"Disconnection error: {e}", exc_info=True)
        else:
            logging.info("SifiBridge already disconnected.")

    @QtCore.pyqtSlot()
    def power_off_device(self):
        """Sends a power-off command to the BioPoint device."""
        if self.is_connected:  # Only send command if connected
            try:
                logging.info("Sending power off command...")
                self.sb.send_command(sbp.DeviceCommand.POWER_OFF)  # Send power-off command
                logging.info("Power off command sent.")
                self.disconnect_bridge()  # Disconnect after sending power off
            except AttributeError as e:  # Handle case where send_command is not available
                logging.error(f"Power off not supported: {e}")  # For older library versions
            except Exception as e:  # Handle other errors during power off
                logging.error(f"Power off error: {e}", exc_info=True)
        else:
            logging.info("Cannot power off: Not connected.")


class PlotWindow(QtWidgets.QMainWindow):
    """
    Main window for displaying and analyzing real-time data from the BioPoint device.
    """

    def __init__(self, worker):
        """
        Initializes the PlotWindow.

        :param worker: The SifiBridgeWorker instance for data acquisition.
        """
        super().__init__()

        self.worker = worker  # Instance of the SifiBridgeWorker

        # Define channel names and sampling frequencies
        self.channel_names = ["EMG", "ECG", "Temperature", "EDA", "PPG", "IMU"]
        self.FS = {"emg": 2000, "ecg": 500, "temperature": 1, "eda": 100, "ppg": 50, "imu": 50}

        # Initialize data buffers for each channel (using deques for efficient appending/popping)
        self.data_buffers = {
            "emg": deque(maxlen=self.FS["emg"] * 10),
            "ecg": deque(maxlen=self.FS["ecg"] * 10),
            "temperature": deque(maxlen=self.FS["temperature"] * 10),
            "eda": deque(maxlen=self.FS["eda"] * 10),
            "ppg_blue": deque(maxlen=int(self.FS["ppg"] * 10)),
            "ppg_green": deque(maxlen=int(self.FS["ppg"] * 10)),
            "ppg_red": deque(maxlen=int(self.FS["ppg"] * 10)),
            "ppg_ir": deque(maxlen=int(self.FS["ppg"] * 10)),
            "ax": deque(maxlen=self.FS["imu"] * 10),
            "ay": deque(maxlen=self.FS["imu"] * 10),
            "az": deque(maxlen=self.FS["imu"] * 10),
        }
        self.start_time = 0  # Not used in current implementation - can be removed
        self.data_start_time = None  # Timestamp of when data acquisition starts
        # Keep track of sample counts for each data type
        self.sample_counts = {
            "emg": 0, "ecg": 0, "temperature": 0, "eda": 0, "ppg": 0, "imu": 0
        }

        self.is_connected = False  # Connection status of the BioPoint device
        self.acquisition_running = False  # Status of the data acquisition process

        self.init_ui()  # Initialize user interface elements
        self.init_plots()  # Initialize plot widgets
        self.connect_signals()  # Connect signals and slots
        self.init_plot_timer()  # Initialize timer for updating plots
        self.update_button_states()  # Initialize button states

    def init_ui(self):
        """Initializes the main window's user interface."""

        self.setWindowTitle("BioPoint Real-time Monitoring")  # Set window title
        self.resize(1200, 900)  # Set window size

        self.central_widget = QtWidgets.QWidget()  # Create a central widget for layout
        self.setCentralWidget(self.central_widget)  # Set the central widget

        self.main_layout = QtWidgets.QVBoxLayout()  # Create main vertical layout

        # Create Menu Bar for connection options:
        menu_bar = self.menuBar()
        connection_menu = menu_bar.addMenu("Connection")

        # Connect Default Action:
        connect_default_action = QtWidgets.QAction("Connect Default", self)
        connect_default_action.triggered.connect(self.connect_default_biopoint)  # Connect action to slot
        connection_menu.addAction(connect_default_action)

        # Connect By MAC Address Action:
        connect_mac_action = QtWidgets.QAction("Connect by MAC Address...", self)
        connect_mac_action.triggered.connect(self.connect_biopoint_mac)  # Connect action to slot
        connection_menu.addAction(connect_mac_action)

        # Create Plot Widgets:
        self.emg_plot_widget = pg.PlotWidget(title="EMG")
        self.ecg_plot_widget = pg.PlotWidget(title="ECG")
        self.temperature_plot_widget = pg.PlotWidget(title="Temperature")
        self.eda_plot_widget = pg.PlotWidget(title="EDA")
        self.ppg_plot_widget = pg.PlotWidget(title="PPG")
        self.imu_norm_plot_widget = pg.PlotWidget()
        self.imu_norm_plot_widget.setTitle("IMU Norm")  # Setting title using setTitle method for illustration

        # Create Plot Curves (one for each signal):
        self.emg_curve = self.emg_plot_widget.plot(pen='y')  # Yellow
        self.ecg_curve = self.ecg_plot_widget.plot(pen='c')  # Cyan
        self.temperature_curve = self.temperature_plot_widget.plot(pen='m')  # Magenta
        self.eda_curve = self.eda_plot_widget.plot(pen='g')  # Green

        # PPG plot has multiple curves (one for each wavelength):
        self.ppg_blue_curve = self.ppg_plot_widget.plot(pen='b', name="Blue")  # Blue
        self.ppg_green_curve = self.ppg_plot_widget.plot(pen='g', name="Green")  # Green
        self.ppg_red_curve = self.ppg_plot_widget.plot(pen='r', name="Red")  # Red
        self.ppg_ir_curve = self.ppg_plot_widget.plot(pen=(255, 255, 255), name="Infrared")  # White

        self.imu_norm_curve = self.imu_norm_plot_widget.plot(pen='m')  # Magenta

        # Add plot widgets to the main layout:
        self.main_layout.addWidget(self.emg_plot_widget)
        self.main_layout.addWidget(self.ecg_plot_widget)
        self.main_layout.addWidget(self.temperature_plot_widget)
        self.main_layout.addWidget(self.eda_plot_widget)
        self.main_layout.addWidget(self.ppg_plot_widget)
        self.main_layout.addWidget(self.imu_norm_plot_widget)

        # Create Control Buttons Layout:
        self.button_layout = QtWidgets.QHBoxLayout()

        self.start_button = QtWidgets.QPushButton("Start Acquisition")
        self.stop_button = QtWidgets.QPushButton("Stop Acquisition")
        self.disconnect_button = QtWidgets.QPushButton("Disconnect")
        self.power_off_button = QtWidgets.QPushButton("Power Off")

        # Connect button clicks to their respective slots:
        self.start_button.clicked.connect(self.start_acquisition)
        self.stop_button.clicked.connect(self.stop_acquisition)
        self.disconnect_button.clicked.connect(self.disconnect_biopoint)
        self.power_off_button.clicked.connect(self.power_off_biopoint)

        # Add buttons to button layout:
        self.button_layout.addWidget(self.start_button)
        self.button_layout.addWidget(self.stop_button)
        self.button_layout.addWidget(self.disconnect_button)
        self.button_layout.addWidget(self.power_off_button)

        # Add button layout to main layout:
        self.main_layout.addLayout(self.button_layout)
        self.central_widget.setLayout(self.main_layout)  # Set main layout for central widget

    def init_plots(self):
        """Initialize plot settings, labels, and other plot-related configurations."""

        # Set axis labels and units for each plot widget
        self.emg_plot_widget.setLabel('left', "Amplitude", units='mV')
        self.emg_plot_widget.setLabel('bottom', "Time", units='s')

        self.ecg_plot_widget.setLabel('left', "Amplitude", units='mV')
        self.ecg_plot_widget.setLabel('bottom', "Time", units='s')

        # Add text items to the ECG plot (example of custom annotations)
        text_scale_time = pg.TextItem("Time Scale: 25 mm/s", color='k')  # Black color
        self.ecg_plot_widget.addItem(text_scale_time)

        text_scale_amp = pg.TextItem("Amplitude Scale: 10 mm/mV", color='k')
        self.ecg_plot_widget.addItem(text_scale_amp)

        self.temperature_plot_widget.setLabel('left', "Temperature", units='°C')
        self.temperature_plot_widget.setLabel('bottom', "Time", units='s')

        self.eda_plot_widget.setLabel('left', "Conductance", units='µS')
        self.eda_plot_widget.setLabel('bottom', "Time", units='s')

        self.ppg_plot_widget.setLabel('left', "Amplitude", units='Arb. Units')
        self.ppg_plot_widget.setLabel('bottom', "Time", units='s')

        self.imu_norm_plot_widget.setLabel('left', "Acceleration", units='g')
        self.imu_norm_plot_widget.setLabel('bottom', "Time", units='s')

    def connect_signals(self):
        """Connects signals from the worker to slots in the main window."""

        self.worker.data_received.connect(self.handle_data)  # New data signal
        self.worker.finished.connect(self.handle_worker_finished)  # Worker finished signal
        self.worker.stopped.connect(self.on_worker_stopped)  # Acquisition stopped signal
        self.worker.connected.connect(self.on_connected_status_changed)  # Connection status changed signal

    def init_plot_timer(self):
        """Initializes the timer for updating the plots."""

        self.plot_timer = QtCore.QTimer()
        self.plot_timer.timeout.connect(self.update_plots)  # Connect timer timeout to update_plots slot
        self.plot_timer.start(50)  # Update every 50ms
        logging.info("Plot timer started.")

    def handle_data(self, data):
        """Handles incoming data from the SifiBridgeWorker."""

        timestamp = time.time()
        if self.data_start_time is None:
            self.data_start_time = timestamp  # Record the initial timestamp

        # EMG data
        if data.get('packet_type') == 'emg' and 'data' in data and isinstance(data['data'], dict) and 'emg' in data[
            'data']:
            emg_data = data['data']['emg']
            self.data_buffers["emg"].extend(emg_data)
            self.sample_counts["emg"] += len(emg_data)


        # ECG data (inverted for conventional display)
        elif data.get('packet_type') == 'ecg' and 'data' in data and isinstance(data['data'], dict) and 'ecg' in data[
            'data']:
            ecg_data = [-val for val in data['data']['ecg']]  # Invert ECG data
            self.data_buffers["ecg"].extend(ecg_data)
            self.sample_counts["ecg"] += len(ecg_data)


        # Temperature data
        elif data.get('packet_type') == 'temperature' and 'data' in data and isinstance(data['data'],
                                                                                        dict) and 'temperature' in data[
            'data']:
            temp_data = data['data']['temperature']
            self.data_buffers["temperature"].extend(temp_data)
            self.sample_counts["temperature"] += len(temp_data)


        # EDA data
        elif data.get('packet_type') == 'eda' and 'data' in data and isinstance(data['data'], dict) and 'eda' in data[
            'data']:
            eda_data = data['data']['eda']
            self.data_buffers["eda"].extend(eda_data)
            self.sample_counts["eda"] += len(eda_data)


        # PPG data (handle multiple wavelengths)
        elif data.get('packet_type') == 'ppg' and 'data' in data and isinstance(data['data'], dict):
            ppg_data = data['data']

            # Determine number of samples for PPG (can vary slightly between wavelengths):
            num_samples_ppg = max(len(ppg_data.get(key, [])) for key in ['b', 'g', 'r', 'ir'])  # More efficient

            self.sample_counts["ppg"] += num_samples_ppg

            for key, buffer_key in zip(['b', 'g', 'r', 'ir'], ['ppg_blue', 'ppg_green', 'ppg_red', 'ppg_ir']):
                if key in ppg_data:
                    self.data_buffers[buffer_key].extend(ppg_data[key])


        # IMU data (3 axes)
        elif data.get('packet_type') == 'imu' and 'data' in data and isinstance(data['data'], dict):
            imu_data = data['data']

            # Determine number of IMU samples:
            num_samples_imu = max(len(imu_data.get(key, [])) for key in ['ax', 'ay', 'az'])

            self.sample_counts["imu"] += num_samples_imu

            for key in ['ax', 'ay', 'az']:
                if key in imu_data:
                    self.data_buffers[key].extend(imu_data[key])

    def update_plots(self):
        """Updates the plots with the latest data."""

        if self.data_start_time is None:  # Don't update if no data has been received yet
            return

        def update_plot(curve, data_buffer, plot_widget, fs, sample_count):
            """Helper function to update a single plot."""

            if data_buffer:  # Check if the data buffer is not empty
                data_array = np.array(list(data_buffer))  # Convert deque to numpy array for plotting
                num_points = len(data_array)

                if num_points > 0:  # Only plot if there are data points available
                    elapsed_time_seconds = sample_count / fs  # Calculate elapsed time
                    time_vector = np.linspace(0, elapsed_time_seconds, num_points)  # Create time vector
                    curve.setData(time_vector, data_array)  # Update curve data
                    plot_widget.enableAutoRange(x=True, y=True)  # Auto-scale axes
            else:
                curve.clear()  # Clear the plot if there's no data

        # Update all the plots using the helper function
        update_plot(self.emg_curve, self.data_buffers["emg"], self.emg_plot_widget, self.FS["emg"],
                    self.sample_counts["emg"])
        update_plot(self.ecg_curve, self.data_buffers["ecg"], self.ecg_plot_widget, self.FS["ecg"],
                    self.sample_counts["ecg"])
        update_plot(self.temperature_curve, self.data_buffers["temperature"], self.temperature_plot_widget,
                    self.FS["temperature"], self.sample_counts["temperature"])
        update_plot(self.eda_curve, self.data_buffers["eda"], self.eda_plot_widget, self.FS["eda"],
                    self.sample_counts["eda"])

        # PPG Plot (multiple curves)
        ppg_lengths = {color: len(self.data_buffers[f"ppg_{color}"]) for color in
                       ["blue", "green", "red", "ir"]}  # Get lengths of PPG data buffers
        max_ppg_len = max(ppg_lengths.values())  # Find max length among PPG wavelengths

        if max_ppg_len > 0:  # Check if any ppg data is available
            elapsed_time_ppg = self.sample_counts["ppg"] / self.FS["ppg"]  # Calculate elapsed time for ppg
            time_ppg = np.linspace(0, elapsed_time_ppg, max_ppg_len)  # Create time vector for ppg

            for color in ["blue", "green", "red", "ir"]:
                data_len = ppg_lengths[color]
                curve = getattr(self, f"ppg_{color}_curve")  # Get plot curve dynamically

                if data_len > 0:
                    buffer_array = np.array(list(self.data_buffers[f"ppg_{color}"]))  # Convert deque to np array
                    curve.setData(time_ppg[-data_len:], buffer_array)  # Update data
            self.ppg_plot_widget.enableAutoRange(x=True, y=True)
        else:
            for color in ["blue", "green", "red", "ir"]:
                getattr(self, f"ppg_{color}_curve").clear()  # Clear plots if no ppg data

        # IMU Plot
        imu_len = len(self.data_buffers["ax"])  # All IMU axes should have the same length
        if imu_len > 0:
            elapsed_time_imu = self.sample_counts["imu"] / self.FS["imu"]  # Calculate elapsed time
            time_imu = np.linspace(0, elapsed_time_imu, imu_len)  # Create time vector

            imu_ax_data = np.array(list(self.data_buffers["ax"]))  # ax data
            imu_ay_data = np.array(list(self.data_buffers["ay"]))  # ay data
            imu_az_data = np.array(list(self.data_buffers["az"]))  # az data
            imu_data = np.column_stack([imu_ax_data, imu_ay_data, imu_az_data])  # Combine data from 3 axes

            norm_data_ms2 = np.linalg.norm(imu_data, axis=1)  # Calculate norm (magnitude of accleration)
            norm_data_g = norm_data_ms2 / 9.80665 - 1.0  # Normalize to g and subtract 1g (gravity)

            self.imu_norm_curve.setData(time_imu, norm_data_g)  # Set data for the IMU plot curve
            self.imu_norm_plot_widget.enableAutoRange(x=True, y=True)
        else:
            self.imu_norm_curve.clear()  # Clear plot if no IMU data

    def handle_worker_finished(self):
        """Handles the 'finished' signal from the worker."""
        logging.info("Worker finished.")  # Indicate that the worker has finished

    def on_worker_stopped(self):
        """Handles the 'stopped' signal from the worker."""
        logging.info("Acquisition stopped.")
        self.acquisition_running = False  # Update the acquisition status flag
        self.update_button_states()  # Update the button states

    def closeEvent(self, event):
        """Handles the window close event."""
        logging.info("Closing application...")

        # Safely stop acquisition and disconnect before closing:
        self.worker.stop_acquisition()  # Stop data acquisition
        self.worker.disconnect_bridge()  # Disconnect device
        self.plot_timer.stop()  # Stop the plot timer

        # Properly quit and cleanup worker thread
        if hasattr(self.worker, 'thread') and self.worker.thread() is not None:  # Make sure thread exists
            self.worker.thread().quit()  # Request the thread to quit
            self.worker.thread().wait()  # Wait for the thread to actually finish (important!)

        self.worker.deleteLater()  # Schedule worker for deletion
        event.accept()  # Accept the close event

    def connect_default_biopoint(self):
        """Initiates connection to BioPoint using default method (in worker thread)."""
        logging.info("Connecting to BioPoint (default)...")
        QtCore.QMetaObject.invokeMethod(self.worker, "connect_default", QtCore.Qt.QueuedConnection)

    def connect_biopoint_mac(self):
        """Gets MAC address from user and initiates connection (in worker thread)."""
        mac_address, ok = QtWidgets.QInputDialog.getText(self, "Connect by MAC Address", "Enter BioPoint MAC Address:")
        if ok and mac_address:
            logging.info(f"Connecting to BioPoint (MAC: {mac_address})...")
            QtCore.QMetaObject.invokeMethod(self.worker, "connect_mac_address", QtCore.Qt.QueuedConnection,
                                            QtCore.Q_ARG(str, mac_address))

    def start_acquisition(self):
        """Starts data acquisition (in worker thread)."""
        if self.is_connected and not self.acquisition_running:  # Only start if connected and not already running
            logging.info("Starting data acquisition...")

            self.data_start_time = None  # Clear timestamps
            for buffer in self.data_buffers.values():
                buffer.clear()  # Clear all buffers before starting new acquisition
            for key in self.sample_counts:
                self.sample_counts[key] = 0  # Reset sample counts

            self.acquisition_running = True  # Update status flag
            QtCore.QMetaObject.invokeMethod(self.worker, "start_acquisition", QtCore.Qt.QueuedConnection)
            self.update_button_states()  # Update button states
        elif not self.is_connected:
            QtWidgets.QMessageBox.warning(self, "Not Connected", "Please connect to BioPoint first.")

    def stop_acquisition(self):
        """Stops data acquisition (in worker thread)."""
        if self.acquisition_running:  # Check if running before stopping
            logging.info("Stopping data acquisition...")
            QtCore.QMetaObject.invokeMethod(self.worker, "stop_acquisition", QtCore.Qt.QueuedConnection)
            self.acquisition_running = False
            self.update_button_states()

    def disconnect_biopoint(self):
        """Disconnects from BioPoint (in worker thread)."""
        logging.info("Disconnecting from BioPoint...")
        QtCore.QMetaObject.invokeMethod(self.worker, "disconnect_bridge", QtCore.Qt.QueuedConnection)

    def power_off_biopoint(self):
        """Sends power off command to BioPoint (in worker thread)."""
        reply = QtWidgets.QMessageBox.question(self, 'Power Off', "Are you sure you want to power off the BioPoint?",
                                               QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                                               QtWidgets.QMessageBox.No)  # Confirm power off with message box
        if reply == QtWidgets.QMessageBox.Yes:
            logging.info("Powering off BioPoint...")
            QtCore.QMetaObject.invokeMethod(self.worker, "power_off_device", QtCore.Qt.QueuedConnection)

    def on_connected_status_changed(self, connected):
        """Handles changes in the connection status."""
        self.is_connected = connected  # Update connection status
        self.update_button_states()  # Update button enable/disable states
        if connected:
            # Clear/reset data buffers and sample counts when reconnecting:
            self.data_start_time = None
            for buffer in self.data_buffers.values():
                buffer.clear()
            for key in self.sample_counts:
                self.sample_counts[key] = 0

    def update_button_states(self):
        """Updates the enabled/disabled state of buttons based on connection and acquisition status."""
        self.start_button.setEnabled(self.is_connected and not self.acquisition_running)
        self.stop_button.setEnabled(self.is_connected and self.acquisition_running)
        self.disconnect_button.setEnabled(self.is_connected)
        self.power_off_button.setEnabled(self.is_connected)


def main():
    """Main function to create and run the application."""
    app = QtWidgets.QApplication(sys.argv)
    worker = SifiBridgeWorker(device_type=sbp.DeviceType.BIOPOINT_V1_3)  # Create the worker object
    thread = QtCore.QThread()  # Create a separate QThread for the worker
    worker.moveToThread(thread)  # Move the worker to the thread

    window = PlotWindow(worker)  # Create main window
    window.show()  # Show the main window
    thread.start()  # Start the thread (which starts the event loop for the worker)

    # Clean up on application exit:
    worker.finished.connect(thread.quit)  # Quit the thread when worker finishes
    worker.finished.connect(worker.deleteLater)  # Delete the worker object after it finishes
    thread.finished.connect(thread.deleteLater)  # Delete the thread object
    app.aboutToQuit.connect(
        window.close)  # Connect application quit signal to the window's close slot for proper cleanup

    sys.exit(app.exec_())  # Start the Qt event loop


if __name__ == "__main__":
    main()
