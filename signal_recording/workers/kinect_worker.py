from PyQt5 import QtCore
import logging
import win32file


class KinectControlWorker(QtCore.QObject):
    """Worker class for controlling Kinect recording via named pipe."""

    connected_changed = QtCore.pyqtSignal(bool)
    recording_status_changed = QtCore.pyqtSignal(bool)
    finished = QtCore.pyqtSignal()

    def __init__(self):
        super().__init__()
        self.pipe_handle = None
        self.is_connected = False
        # Set by plot_window before invoking start_kinect_recording
        self._pending_path = "."
        self._pending_set = 1

    @QtCore.pyqtSlot()
    def connect_to_kinect(self):
        """Connect to the Kinect C++ application via named pipe."""
        try:
            logging.info("Connecting to Kinect named pipe...")
            self.pipe_handle = win32file.CreateFile(
                "\\\\.\\pipe\\mynamedpipe",
                win32file.GENERIC_READ | win32file.GENERIC_WRITE,
                0, None,
                win32file.OPEN_EXISTING,
                0, None)

            self.is_connected = True
            self.connected_changed.emit(True)
            logging.info("Connected to Kinect pipe successfully!")

        except Exception as e:
            logging.error(f"Failed to connect to Kinect pipe: {e}")
            logging.error("Make sure the C++ Kinect application is running first.")
            self.is_connected = False
            self.connected_changed.emit(False)

    @QtCore.pyqtSlot()
    def disconnect_from_kinect(self):
        """Disconnect from the Kinect pipe."""
        if self.pipe_handle and self.is_connected:
            try:
                win32file.CloseHandle(self.pipe_handle)
                self.pipe_handle = None
                self.is_connected = False
                self.connected_changed.emit(False)
                logging.info("Disconnected from Kinect pipe")
            except Exception as e:
                logging.error(f"Error disconnecting from Kinect: {e}")

    def _read_ack(self):
        """Read and log ACK response from C++ to drain the pipe buffer."""
        if not self.pipe_handle:
            return None
        try:
            _, data = win32file.ReadFile(self.pipe_handle, 65536)
            response = data.decode('utf-8', errors='replace')
            logging.info(f"[Kinect] ACK: {response[:200]}")
            return response
        except Exception as e:
            logging.warning(f"[Kinect] Failed to read ACK: {e}")
            return None

    @QtCore.pyqtSlot()
    def start_kinect_recording(self):
        """Send START_RECORDING|path|set_num command to Kinect and read ACK."""
        if not self.is_connected or not self.pipe_handle:
            logging.warning("Cannot start Kinect recording: Not connected to pipe")
            return

        path = self._pending_path or "."
        set_num = self._pending_set or 1

        try:
            command = f"START_RECORDING|{path}|{set_num}"
            win32file.WriteFile(self.pipe_handle, command.encode())
            logging.info(f"Sent START_RECORDING: path={path}, set={set_num}")
            self._read_ack()  # drain ACK_START|timestamp|filename
            self.recording_status_changed.emit(True)
        except Exception as e:
            logging.error(f"Error sending START_RECORDING command: {e}")

    @QtCore.pyqtSlot()
    def stop_kinect_recording(self):
        """Send STOP_RECORDING command to Kinect and read ACK."""
        if not self.is_connected or not self.pipe_handle:
            logging.warning("Cannot stop Kinect recording: Not connected to pipe")
            return

        try:
            command = "STOP_RECORDING"
            win32file.WriteFile(self.pipe_handle, command.encode())
            logging.info("Sent STOP_RECORDING command to Kinect")
            self._read_ack()  # drain ACK_STOP|timestamp|frames|filename
            self.recording_status_changed.emit(False)
        except Exception as e:
            logging.error(f"Error sending STOP_RECORDING command: {e}")
