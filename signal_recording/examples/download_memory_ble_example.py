import logging
import time
import sifi_bridge_py as sbp
from sifi_bridge_py.sifi_bridge import DeviceType, PacketType


def main() -> None:
    sb = sbp.SifiBridge(publishers="csv://")

    logging.info("Waiting for BioPoint_v1_3 …")
    while not sb.connect(DeviceType.BIOPOINT_V1_3):
        time.sleep(0.25)  # avoid a tight spin-loop

    total_kb = sb.start_memory_download()
    logging.info("Started memory download: %d KB", total_kb)
    print(f"Start memory download for {total_kb} KB")

    downloaded_kb = 0
    last_percent = -1
    data = []
    while True:
        pkt = sb.get_data()

        # ---------- 1. Finished? ----------
        if pkt.get("status") == "memory_download_completed":
            break
        elif pkt.get("packet_type") == "status":
            continue
        # each data packet is 227 bytes
        downloaded_kb += 227 / 1000
        # ---------- 4. Console progress ----------
        percent = int(pkt.get("download_progress", 0))
        if percent != last_percent:
            # carriage-return
            data.append(pkt)
            print(
                f"\rDownloading… {percent:3d}% ({downloaded_kb:.2f}/{total_kb} KB)",
                end="",
            )
            last_percent = percent

        # if percent >= 99:
        #     break
    print(f"Downloaded the following data packets: {data}")
    print(f"\nMemory download complete for {total_kb} KB")
    
    sb.disconnect()


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    main()
