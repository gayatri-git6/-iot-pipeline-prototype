import os
import time
import random
import requests
from typing import Dict, Optional, Tuple
from datetime import datetime, timezone


def generate_sensor_data() -> Dict[str, float | str]:
    """
    Simulate temperature (20-45 °C) and humidity (30-80 %) readings with a UTC timestamp.
    Returns a dict like:
        {"temperature": 32.5, "humidity": 61.3, "timestamp": "2025-10-05T14:30:00Z"}
    """
    temperature = round(random.uniform(20.0, 45.0), 1)
    humidity = round(random.uniform(30.0, 80.0), 1)
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"temperature": temperature, "humidity": humidity, "timestamp": timestamp}


def enrich_data(sensor_data: Dict[str, float | str]) -> Dict[str, float | str]:
    """
    Apply a simple rule: if temperature > 40 => ALERT else NORMAL. Adds a 'status' field.
    """
    temperature_value = float(sensor_data.get("temperature", 0))
    status = "ALERT" if temperature_value > 40.0 else "NORMAL"
    enriched = dict(sensor_data)
    enriched["status"] = status
    return enriched


def send_to_cloud(
    data: Dict[str, float | str],
    api_key: Optional[str] = None,
    include_status_field: bool = False,
) -> Tuple[bool, str]:
    """
    Send data to ThingSpeak via HTTP GET.

    - field1: temperature
    - field2: humidity
    - field3 (optional): status (string)

    Returns (success, message). On success, message contains ThingSpeak entry id.
    """
    key = api_key or os.getenv("THINGSPEAK_API_KEY")
    if not key:
        return False, "Missing THINGSPEAK_API_KEY. Set env var or pass api_key."

    try:
        params: Dict[str, str] = {
            "api_key": key,
            "field1": str(data["temperature"]),
            "field2": str(data["humidity"]),
        }
        if include_status_field and "status" in data:
            params["field3"] = str(data["status"])  # Note: charts prefer numeric; fine for demo

        response = requests.get("https://api.thingspeak.com/update", params=params, timeout=10)
        if response.status_code == 200 and response.text.strip().isdigit():
            return True, response.text.strip()
        return False, f"ThingSpeak error: {response.status_code} {response.text.strip()}"
    except requests.RequestException as exc:
        return False, f"Request failed: {exc}"


def send_to_webhook(data: Dict[str, float | str], webhook_url: Optional[str]) -> Tuple[bool, str]:
    """
    Send JSON payload to a webhook (Zapier/Make/IFTTT). Returns (success, message).
    """
    if not webhook_url:
        return False, "Missing WEBHOOK_URL. Set env var to your Zapier/Make hook."
    try:
        response = requests.post(
            webhook_url,
            json=data,
            headers={"Content-Type": "application/json"},
            timeout=10,
        )
        if 200 <= response.status_code < 300:
            return True, f"{response.status_code}"
        return False, f"Webhook error: {response.status_code} {response.text.strip()}"
    except requests.RequestException as exc:
        return False, f"Webhook request failed: {exc}"


def write_to_file(data: Dict[str, float | str], file_path: Optional[str]) -> Tuple[bool, str]:
    """
    Append a JSON line to a local file (NDJSON). Returns (success, message).
    """
    log_path = file_path or "data.jsonl"
    try:
        # Ensure directory exists
        directory = os.path.dirname(log_path)
        if directory and not os.path.exists(directory):
            os.makedirs(directory, exist_ok=True)

        import json

        with open(log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(data, separators=(",", ":")) + "\n")
        return True, log_path
    except OSError as exc:
        return False, f"File write failed: {exc}"


def main() -> None:
    sleep_seconds_env = os.getenv("SLEEP_SECONDS", "5")
    try:
        sleep_seconds = max(1, int(sleep_seconds_env))
    except ValueError:
        sleep_seconds = 5

    include_status_env = os.getenv("THINGSPEAK_INCLUDE_STATUS", "false").lower()
    include_status = include_status_env in {"1", "true", "yes", "y"}

    webhook_url = os.getenv("WEBHOOK_URL")
    log_file = os.getenv("LOG_FILE")
    file_sink_flag = os.getenv("FILE_SINK", "").lower() in {"1", "true", "yes", "y"}
    api_key_present = bool(os.getenv("THINGSPEAK_API_KEY"))

    if log_file or file_sink_flag:
        target_file = log_file or "data.jsonl"
        print("Starting IoT data stream: temperature/humidity -> Local JSONL file")
        print(f"Interval: {sleep_seconds}s | Log file: {target_file}")
    elif webhook_url:
        print("Starting IoT data stream: temperature/humidity -> Webhook (Zapier/Make)")
        print(f"Interval: {sleep_seconds}s | WEBHOOK_URL set")
    elif api_key_present:
        print("Starting IoT data stream: temperature/humidity -> ThingSpeak")
        print(f"Interval: {sleep_seconds}s | Include status field3: {include_status}")
    else:
        print("[setup] Missing destinations. Set one of:")
        print(" - export LOG_FILE=./data.jsonl or FILE_SINK=true (local file)")
        print(" - export WEBHOOK_URL=https://hooks.zapier.com/... (no-code demo)")
        print(" - export THINGSPEAK_API_KEY=YOUR_WRITE_API_KEY (ThingSpeak)")
        return
    print("Press Ctrl+C to stop.\n")

    try:
        while True:
            sensor_data = generate_sensor_data()
            enriched_data = enrich_data(sensor_data)

            if log_file or file_sink_flag:
                ok, message = write_to_file(enriched_data, log_file)
            elif webhook_url:
                ok, message = send_to_webhook(enriched_data, webhook_url)
            else:
                ok, message = send_to_cloud(enriched_data, include_status_field=include_status)
            ts = enriched_data["timestamp"]
            temp = enriched_data["temperature"]
            hum = enriched_data["humidity"]
            status = enriched_data["status"]

            if ok:
                print(f"[{ts}] Sent -> temp={temp}C hum={hum}% status={status} | info={message}")
            else:
                print(f"[{ts}] Send failed -> temp={temp}C hum={hum}% status={status} | {message}")

            time.sleep(sleep_seconds)
    except KeyboardInterrupt:
        print("\nStopped streaming.")


if __name__ == "__main__":
    main()