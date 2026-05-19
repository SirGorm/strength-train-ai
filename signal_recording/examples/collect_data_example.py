# Import the necessary libraries
import time  # Used for time-related functions, like creating delays and measuring time intervals
import sifi_bridge_py as sbp  # This is the Sifi Bridge library for Python, used to interact with the BioPoint device (available here: https://github.com/SiFiLabs/sifi-bridge-py)

# This check ensures that the code inside this block will only run when the script is executed directly
# It's a standard practice in Python to put the main logic of a program inside this block
if __name__ == '__main__':
    # Create an instance of the SifiBridge class. This object will be used to manage the connection and data streaming from the BioPoint device.
    sifi_bridge = sbp.SifiBridge()

    # Establish a connection to the BioPoint device
    # sbp.DeviceType.BIOPOINT_V1_3 specifies the type of device you are connecting to.
    sifi_bridge.connect(handle=sbp.DeviceType.BIOPOINT_V1_3)

    # Configure the data channels you want to receive from the BioPoint
    # In this case, we are enabling:
    # ecg: Electrocardiogram
    # emg: Electromyography
    # eda: Electrodermal Activity
    # imu: Inertial Measurement Unit (for motion tracking)
    # ppg: Photoplethysmography
    sifi_bridge.set_channels(ecg=True, emg=True, eda=True, imu=True, ppg=True)

    # Start the data acquisition from the BioPoint device
    sifi_bridge.start()

    # Record the current time to measure how long we've been collecting data
    start = time.time()

    # This loop will run for 10 seconds, continuously fetching and printing data
    while time.time() - start < 10:
        # Retrieve the latest data from the BioPoint
        # The get_data() function returns a collection of sensor readings
        print(sifi_bridge.get_data())

    # Stop the data acquisition from the BioPoint
    sifi_bridge.stop()

    # Disconnect from the BioPoint device
    sifi_bridge.disconnect()

    # Print a message to the console to indicate that the script has finished its main tasks
    print('Done')

    # Pause the script for 1 second before it completely exits
    # This can be useful to ensure all cleanup processes have time to complete
    time.sleep(1)