import sys
import os
import logging
from pathlib import Path

# Shared logs directory: scr/logs/ (same as ML pipeline)
_LOGS_DIR = Path(__file__).parent.parent / "logs"
_LOGS_DIR.mkdir(parents=True, exist_ok=True)

_FMT = '%(asctime)s - %(levelname)s - %(message)s'

class _IsRawFilter(logging.Filter):
    """Slipper gjennom kun rå JSON/kommando-linjer fra sifi_bridge_py."""
    def filter(self, record):
        msg = record.getMessage()
        return msg.startswith('{') or msg.startswith('[')

class _NoRawFilter(logging.Filter):
    """Blokkerer rå JSON/kommando-linjer — kun app-logger."""
    def filter(self, record):
        return not self._is_raw(record)
    def _is_raw(self, record):
        msg = record.getMessage()
        return msg.startswith('{') or msg.startswith('[')

# Hoved-logg: kun app-meldinger
_app_handler = logging.FileHandler(_LOGS_DIR / 'signalrecording.log')
_app_handler.addFilter(_NoRawFilter())
_app_handler.setFormatter(logging.Formatter(_FMT))

# Rådata-logg: kun sifi_bridge_py JSON + kommandoer
_raw_handler = logging.FileHandler(_LOGS_DIR / 'sifibridge_raw.log')
_raw_handler.addFilter(_IsRawFilter())
_raw_handler.setFormatter(logging.Formatter(_FMT))

logging.basicConfig(
    level=logging.INFO,
    format=_FMT,
    handlers=[_app_handler, _raw_handler]
)

from PyQt5 import QtWidgets, QtCore
from workers.sifi_worker import SifiBridgeWorker
from workers.kinect_worker import KinectControlWorker
from ui.plot_window import PlotWindow
import sifi_bridge_py as sbp


def main():
    app = QtWidgets.QApplication(sys.argv)

    # Create workers
    worker = SifiBridgeWorker(device_type=sbp.DeviceType.BIOPOINT_V1_3)
    kinect_worker = KinectControlWorker()

    # Create threads
    thread = QtCore.QThread()
    kinect_thread = QtCore.QThread()

    worker.moveToThread(thread)
    kinect_worker.moveToThread(kinect_thread)

    window = PlotWindow(worker, kinect_worker)
    window.show()

    # Initialize SifiBridge after thread starts (runs in worker thread)
    thread.started.connect(worker.initialize_bridge)

    # Show error dialog if SifiBridge initialization fails
    def on_init_error(msg):
        QtWidgets.QMessageBox.warning(window, "SifiBridge Error", msg)

    worker.init_error.connect(on_init_error)

    thread.start()
    kinect_thread.start()

    # Cleanup: SifiBridge worker thread
    worker.finished.connect(thread.quit)
    worker.finished.connect(worker.deleteLater)
    thread.finished.connect(thread.deleteLater)

    # Cleanup: Kinect worker thread
    kinect_worker.finished.connect(kinect_thread.quit)
    kinect_worker.finished.connect(kinect_worker.deleteLater)
    kinect_thread.finished.connect(kinect_thread.deleteLater)

    def on_quit():
        """Graceful shutdown of all threads on app exit."""
        window.close()

        # Stop threads that are still running
        if thread.isRunning():
            thread.quit()
            thread.wait(3000)
        if kinect_thread.isRunning():
            kinect_thread.quit()
            kinect_thread.wait(3000)

    app.aboutToQuit.connect(on_quit)

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
