from PyQt5 import QtCore
import os
import logging
import sifi_bridge_py as sbp
import time
import queue


class SifiBridgeWorker(QtCore.QObject):
    """Worker class for handling data acquisition from the SifiBridge device in a separate thread."""

    data_received = QtCore.pyqtSignal(dict)
    finished = QtCore.pyqtSignal()
    stopped = QtCore.pyqtSignal()
    connected = QtCore.pyqtSignal(bool)
    reconnecting = QtCore.pyqtSignal()
    battery_updated = QtCore.pyqtSignal(int)
    init_error = QtCore.pyqtSignal(str)
    memory_download_complete = QtCore.pyqtSignal(dict)

    def __init__(self, device_type=sbp.DeviceType.BIOPOINT_V1_3):
        super().__init__()
        self.sb = None
        self.device_type = device_type
        self.running = False
        self.is_connected = False
        self.attempts = 15
        self._data_queue = queue.Queue(maxsize=1000)  # display (lossy)
        self._record_queue = queue.Queue()             # recording (lossless, fallback: publisher CSV)
        self._last_mac_address = None
        self.packet_timeout = 5.0          # seconds without data before reconnect attempt
        self.max_reconnect_attempts = 5
        self._lost_packet_count = 0



    @QtCore.pyqtSlot()
    def connect_default(self):
        """Attempts to connect to the BioPoint device using the default method."""
        self.connect_bridge()

    @QtCore.pyqtSlot(str)
    def connect_mac_address(self, mac_address):
        """Attempts to connect to the BioPoint device using a specified MAC address."""
        self.connect_bridge(mac_address=mac_address)

    def connect_bridge(self, mac_address=None,retry_delay=1):
        """Establishes a connection to the SifiBridge device."""
        if self.sb is None:
            logging.error("Cannot connect: SifiBridge not initialized")
            self.connected.emit(False)
            return False
        for attempt in range(self.attempts):
            try:
                if mac_address:
                    success = self.sb.connect(mac_address)
                else:
                    success = self.sb.connect(self.device_type)

                if success:
                    logging.info(f"SifiBridge connected (MAC: {mac_address if mac_address else 'Default'})")
                    self.is_connected = True
                    self._last_mac_address = mac_address
                    self.connected.emit(True)
                    return True

                logging.warning(f"Failed to connect (MAC: {mac_address if mac_address else 'Default'}). Retrying... {attempt+1}/{self.attempts}")
            except Exception as e:
                logging.error(f"Connection error: {e}", exc_info=True)

            time.sleep(retry_delay)

        logging.warning(f"Connection failed. Max connection attempts reached")  
        return False
    

    @QtCore.pyqtSlot()
    def initialize_bridge(self):
        try:
            self.sb = sbp.SifiBridge()
            logging.info("SifiBridge initialized (no CSV publisher — data saved via recording queue and device memory)")
            self.devices = self.sb.list_devices(sbp.ListSources.BLE)
            logging.info(f"Available devices: {self.devices}")
            self.init_error.emit("")  
        except Exception as e:
            logging.error(f"Bridge init failed: {e}", exc_info=True)
            self.init_error.emit(str(e))

    def configure_bridge(self):
        """Configures the SifiBridge device to stream the desired data channels."""
        try:
            self.sb.configure_sensors(ecg=True, emg=True, eda=True, imu=True, ppg=True)
            self.sb.configure_sampling_freqs(ecg=500, emg=2000, eda=50, ppg=100, imu=100)
            self.sb.set_memory_mode(sbp.MemoryMode.BOTH) # Streaming and save to memory            
            self.sb.set_ble_power(sbp.BleTxPower.HIGH)
            self.sb.set_filters(False)
            #self.sb.configure_ecg(bandpass=False, flo=0,fhi=20)
            #self.sb.configure_emg(bandpass=False, flo=20,fhi=300, dc_notch=False, mains_notch=50)
            self.sb.configure_ppg(ir=9,red=9,green=9,blue=9,sens=sbp.PpgSensitivity.MEDIUM, avg=2)
            self.sb.set_low_latency_mode(False)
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
            logging.warning("SifiBirdgeWorker not configuret")
            return

        self.running = True
        try:
            self.sb.start()
            time.sleep(0.2)
            logging.info("Data acquisition started.")
            self.acquire_data()            
        except Exception as e:
            logging.error(f"Acquisition error: {e}", exc_info=True)
        finally:
            self.stopped.emit()

    def _attempt_reconnect(self):
        """Stop, disconnect, reconnect and reconfigure. Returns True on success."""
        self.reconnecting.emit()
        logging.warning("Connection lost — attempting reconnect...")
        for stop_fn in (self.sb.stop, self.sb.disconnect):
            try:
                stop_fn()
            except Exception:
                pass
        self.is_connected = False

        if not self.connect_bridge(mac_address=self._last_mac_address):
            logging.error("Reconnect failed: could not re-establish BLE connection.")
            return False
        if not self.configure_bridge():
            logging.error("Reconnect failed: could not reconfigure sensors.")
            return False
        try:
            self.sb.start()
            time.sleep(0.2)
            logging.info("Reconnected and acquisition restarted.")
            return True
        except Exception as e:
            logging.error(f"Reconnect failed: could not restart acquisition: {e}")
            return False

    def acquire_data(self):
        packets_received = 0
        last_packet_time = time.time()
        startup_checked = False
        startup_window = []
        _seen_packet_types = set()   # debug: log first occurrence of each packet_type

        while self.running:
            try:
                packet = self.sb.get_data(timeout=0.5)
                if packet:
                    last_packet_time = time.time()

                    # --- Debug: log first occurrence of each packet_type ---
                    ptype = packet.get('packet_type')
                    if ptype not in _seen_packet_types:
                        _seen_packet_types.add(ptype)
                        logging.info(f"[DEBUG] New packet_type seen: {ptype!r} | keys: {list(packet.keys())} | data keys: {list(packet.get('data', {}).keys()) if isinstance(packet.get('data'), dict) else packet.get('data')}")

                    # --- Startup validation (first 10 packets) ---
                    if not startup_checked:
                        startup_window.append(packet)
                        if len(startup_window) >= 10:
                            lost = sum(1 for p in startup_window if p.get('status') == 'lost_data')
                            if lost == 0:
                                logging.info("Startup OK: all initial packets received without loss.")
                                print("Startup OK: all initial packets received without loss.")
                            else:
                                logging.warning(f"Startup: {lost}/{len(startup_window)} initial packets had lost_data status.")
                            startup_checked = True

                    # --- Lost-packet logging ---
                    if packet.get('status') == 'lost_data':
                        self._lost_packet_count += 1
                        logging.warning(f"Lost data packet (total: {self._lost_packet_count})")

                    # --- Battery from STATUS packets (not forwarded to record/display queues) ---
                    if packet.get('packet_type') == 'status':
                        battery = packet.get('data', {}).get('battery_%')
                        if battery is not None:
                            if isinstance(battery, list):
                                battery = battery[0] if battery else None
                            if battery is not None:
                                self.battery_updated.emit(int(battery))
                        continue

                    # Recording queue — lossless, never drops
                    self._record_queue.put_nowait(packet)
                    # Display queue — lossy, drops when full
                    try:
                        self._data_queue.put_nowait(packet)
                    except queue.Full:
                        logging.debug("Display queue full; dropping display sample (recording unaffected)")
                    packets_received += 1
                    if packets_received % 100 == 0:
                        self.data_received.emit(packet)
                else:
                    # No packet received — check for timeout
                    elapsed = time.time() - last_packet_time
                    if elapsed > self.packet_timeout:
                        logging.warning(f"No data for {elapsed:.1f}s — attempting reconnect...")
                        if self._attempt_reconnect():
                            last_packet_time = time.time()
                            startup_checked = False
                            startup_window = []
                        else:
                            logging.error("Reconnect failed — stopping acquisition.")
                            self.running = False
            except Exception as e:
                logging.error(f"{e}")
        logging.info(f"Data acquisition loop finished. Total lost packets: {self._lost_packet_count}")

    # Sampling rates used when computing CSV timestamps during memory download
    _DOWNLOAD_FS = {
        'emg': 2000, 'ecg': 500, 'eda': 50, 'temperature': 1,
        'ppg_ir': 100, 'ppg_red': 100, 'ppg_green': 100, 'ppg_blue': 100,
        'ax': 100, 'ay': 100, 'az': 100,
    }

    @QtCore.pyqtSlot()
    def download_memory(self):
        """Downloads data from device memory and writes CSV files directly (no publisher needed)."""
        import csv
        import threading
        from pathlib import Path
        from tqdm import tqdm

        memory_base = Path(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))) / "memory_data"
        memory_base.mkdir(exist_ok=True)

        # start_memory_download() blocks forever if device doesn't respond (no timeout in library).
        # Run it in a daemon thread with a 15-second timeout to avoid hanging the app.
        result = [None]
        error = [None]

        def _start():
            try:
                result[0] = self.sb.start_memory_download()
            except Exception as e:
                error[0] = e

        t = threading.Thread(target=_start, daemon=True)
        t.start()
        t.join(timeout=15.0)

        if t.is_alive():
            logging.error("Memory download timed out: device did not respond to status request. "
                          "Device memory may be full or the device is in an unexpected state.")
            print("Error: device did not respond within 15 seconds. "
                  "Try erasing memory (File → Erase memory) and reconnecting.")
            return

        if error[0] is not None:
            logging.error(f"Memory download failed: {error[0]}")
            print(f"Error starting memory download: {error[0]}")
            return

        kb = result[0]
        if kb <= 0:
            logging.info("No data in memory")
            print("No data in memory.")
            return

        ts = time.strftime("%Y%m%d_%H%M%S")
        dest = memory_base / f"download_{ts}"
        dest.mkdir(exist_ok=True)
        logging.info(f"Downloading {kb} kB from device memory → {dest.resolve()}")
        print(f"Downloading {kb} kB from device memory → {dest.resolve()}")

        download_start = time.time()
        packets_received = 0
        progress = tqdm(total=kb, unit='kB', desc='Downloading')

        # CSV state: channel → (file_handle, csv.writer, sample_count)
        csv_handles: dict = {}
        sample_counts: dict = {}

        def _get_writer(channel):
            if channel not in csv_handles:
                f = open(dest / f"{channel}.csv", 'w', newline='')
                w = csv.writer(f)
                w.writerow(['timestamp', channel])
                csv_handles[channel] = (f, w)
                sample_counts[channel] = 0
            return csv_handles[channel][1]

        def _write(channel, values):
            if not values:
                return
            w = _get_writer(channel)
            idx = sample_counts[channel]
            fs = self._DOWNLOAD_FS.get(channel, 100)
            for i, v in enumerate(values):
                if v is not None:
                    w.writerow([round(download_start + (idx + i) / fs, 6), v])
            sample_counts[channel] = idx + len(values)

        try:
            while True:
                packet = self.sb.get_data(timeout=20.0)
                if not packet:
                    logging.warning("Timeout while downloading memory")
                    print("Timeout while downloading memory")
                    break

                packets_received += 1
                progress.n = min(packets_received * 0.227, kb)
                progress.refresh()

                if self.sb.is_memory_download_completed(packet):
                    break

                ptype = packet.get('packet_type')
                d = packet.get('data', {})
                if not isinstance(d, dict):
                    continue

                if ptype == 'emg' and 'emg' in d:
                    _write('emg', d['emg'])
                elif ptype == 'ecg' and 'ecg' in d:
                    _write('ecg', d['ecg'])
                elif ptype == 'eda' and 'eda' in d:
                    _write('eda', d['eda'])
                elif ptype == 'temperature' and 'temperature' in d:
                    _write('temperature', d['temperature'])
                elif ptype == 'ppg':
                    for key, ch in [('ir', 'ppg_ir'), ('r', 'ppg_red'), ('g', 'ppg_green'), ('b', 'ppg_blue')]:
                        if key in d:
                            _write(ch, d[key])
                elif ptype == 'imu':
                    for key in ['ax', 'ay', 'az']:
                        if key in d:
                            vals = d[key] if isinstance(d[key], list) else [d[key]]
                            _write(key, vals)

                if packets_received % 1000 == 0:
                    elapsed = time.time() - download_start
                    rate = (packets_received * 0.227) / elapsed
                    logging.info(f"Downloaded {packets_received} packets ({rate:.1f} kBps)")
        finally:
            progress.close()
            for fh, _ in csv_handles.values():
                fh.close()

        logging.info(f"Downloaded {packets_received} packets")
        print(f"Downloaded {packets_received} packets")

        saved_files = sorted(dest.iterdir())
        if saved_files:
            logging.info(f"Memory download saved to: {dest.resolve()}")
            print(f"\nMemory download saved to:\n  {dest.resolve()}")
            print(f"  Files: {[f.name for f in saved_files]}")
        else:
            logging.warning("No data packets received during memory download.")
            print("Warning: no data packets received. Check if acquisition was stopped first.")

    @QtCore.pyqtSlot()
    def erase_memory(self):
        self.sb.send_command(sbp.DeviceCommand.ERASE_ONBOARD_MEMORY)
        logging.info("Onboard memory erased.")


        
    @QtCore.pyqtSlot()
    def stop_acquisition(self):
        """Stops the data acquisition process and automaticly downloads the data"""
        logging.info("Trying to stop data acquisition...")
        self.running = False
        try:
            
            self.sb.stop() # Stop acquisition
            #self.download_memory()
            #self.sb.send_command(sbp.DeviceCommand.ERASE_ONBOARD_MEMORY)      
            #logging.info("Memory erased")     
            logging.info("Data acquisition stopped.")
            
        except Exception as e:
            logging.error(f"Error stopping acquisition: {e}", exc_info=True)

    @QtCore.pyqtSlot()
    def disconnect_bridge(self):
        """Disconnects from the SifiBridge device."""
        if self.is_connected:
            try:
                logging.info("Disconnecting SifiBridge...")
                
                self.sb.stop()
                self.sb.disconnect()
                self.is_connected = False
                self.connected.emit(False)
                logging.info("SifiBridge disconnected.")
            except Exception as e:
                logging.error(f"Disconnection error: {e}", exc_info=True)
        else:
            logging.info("SifiBridge already disconnected.")

    @QtCore.pyqtSlot()
    def power_off_device(self):
        """Sends a power-off command to the BioPoint device."""
        if self.is_connected:
            try:
                logging.info("Sending power off command...")
                self.sb.stop()
                self.sb.send_command(sbp.DeviceCommand.POWER_OFF)
                logging.info("Power off command sent.")
                self.disconnect_bridge()
            except AttributeError as e:
                logging.error(f"Power off not supported: {e}")
            except Exception as e:
                logging.error(f"Power off error: {e}", exc_info=True)
        else:
            logging.info("Cannot power off: Not connected.")
