import argparse
import json
import math
import random
import time
from pathlib import Path
from bisect import bisect_right
from datetime import datetime, timezone


def haversine(a, b):
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)

    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2)
        * math.sin((lon2 - lon1) / 2) ** 2
    )

    return 6371000 * 2 * math.asin(math.sqrt(min(1, h)))


def bearing(a, b):
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)

    delta = lon2 - lon1
    y = math.sin(delta) * math.cos(lat2)
    x = (
        math.cos(lat1) * math.sin(lat2)
        - math.sin(lat1) * math.cos(lat2) * math.cos(delta)
    )

    return (math.degrees(math.atan2(y, x)) + 360) % 360


def get_position(points, cumulative, distance):
    i = min(
        len(points) - 2,
        max(0, bisect_right(cumulative, distance) - 1)
    )

    a, b = points[i], points[i + 1]
    segment = cumulative[i + 1] - cumulative[i]

    ratio = (distance - cumulative[i]) / segment if segment else 0

    latitude = a[0] + (b[0] - a[0]) * ratio
    longitude = a[1] + (b[1] - a[1]) * ratio

    return latitude, longitude, bearing(a, b)


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--transport",
        choices=["offline", "mqtt", "https"],
        default="offline"
    )
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--interval", type=float, default=3)

    args = parser.parse_args()

    route_path = (
        Path(__file__).resolve().parents[1]
        / "frontend" / "route06.json"
    )

    route = json.loads(route_path.read_text(encoding="utf-8"))
    points = route["polyline"]
    stops = route["stops"]

    cumulative = [0.0]

    for i in range(1, len(points)):
        cumulative.append(
            cumulative[-1] + haversine(points[i - 1], points[i])
        )

    total = cumulative[-1]
    distances = [total * i / 5 for i in range(5)]
    speeds = [random.uniform(25, 35) for _ in range(5)]

    client = None
    connection = None
    topic = "bus/location"
    region = "us-east-1"

    if args.transport != "offline":
        import boto3

        endpoint = boto3.client(
            "iot", region_name=region
        ).describe_endpoint(
            endpointType="iot:Data-ATS"
        )["endpointAddress"]

        if args.transport == "https":
            client = boto3.client(
                "iot-data",
                region_name=region,
                endpoint_url=f"https://{endpoint}"
            )

        elif args.transport == "mqtt":
            from awscrt import auth, mqtt
            from awsiot import mqtt_connection_builder

            connection = (
                mqtt_connection_builder
                .websockets_with_default_aws_signing(
                    endpoint=endpoint,
                    region=region,
                    credentials_provider=(
                        auth.AwsCredentialsProvider.new_default_chain()
                    ),
                    client_id="bus-tracking-simulator",
                    clean_session=True,
                    keep_alive_secs=30
                )
            )

            connection.connect().result(timeout=20)

    try:
        for step in range(args.rounds):
            for i in range(5):
                speeds[i] = min(
                    45,
                    max(10, speeds[i] + random.uniform(-3, 3))
                )

                distances[i] = min(
                    total,
                    distances[i] + speeds[i] / 3.6 * args.interval
                )

                if distances[i] >= total:
                    speeds[i] = 0

                lat, lon, heading = get_position(
                    points, cumulative, distances[i]
                )

                next_stop = next(
                    (s for s in stops if s["dist_m"] > distances[i]),
                    None
                )

                message = {
                    "busId": f"bus-{i + 1:02d}",
                    "routeId": str(route["route"]),
                    "latitude": round(lat, 6),
                    "longitude": round(lon, 6),
                    "speed": round(speeds[i], 1),
                    "timestamp": datetime.now(timezone.utc)
                        .isoformat().replace("+00:00", "Z"),
                    "heading": round(heading),
                    "distM": round(distances[i]),
                    "nextStop": next_stop["name"] if next_stop else "",
                    "distToNextStopM": round(
                        next_stop["dist_m"] - distances[i]
                    ) if next_stop else 0
                }

                payload = json.dumps(message, ensure_ascii=False)

                if client:
                    client.publish(
                        topic=topic,
                        qos=1,
                        payload=payload
                    )

                elif connection:
                    future, _ = connection.publish(
                        topic=topic,
                        payload=payload,
                        qos=mqtt.QoS.AT_LEAST_ONCE
                    )
                    future.result(timeout=20)

                print(payload, flush=True)

            if step < args.rounds - 1:
                time.sleep(args.interval)

    finally:
        if connection:
            connection.disconnect().result(timeout=10)


if __name__ == "__main__":
    main()
