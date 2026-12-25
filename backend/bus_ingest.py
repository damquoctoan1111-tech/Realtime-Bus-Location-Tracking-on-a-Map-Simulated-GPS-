import json
import os
import boto3
from decimal import Decimal, InvalidOperation
from datetime import datetime, timezone
from botocore.exceptions import ClientError

dynamodb = boto3.resource("dynamodb")
table = dynamodb.Table("BusLocations")


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise ValueError("Invalid number")

    value = Decimal(str(value))

    if not value.is_finite():
        raise ValueError("Invalid number")

    return value


def lambda_handler(event, context):
    try:
        bus_id = event["busId"]
        route_id = event["routeId"]

        if not isinstance(bus_id, str) or not bus_id.strip():
            raise ValueError("Invalid busId")

        if not isinstance(route_id, str) or not route_id.strip():
            raise ValueError("Invalid routeId")

        latitude = number(event["latitude"])
        longitude = number(event["longitude"])
        speed = number(event["speed"])

        if not -90 <= latitude <= 90:
            raise ValueError("Invalid latitude")

        if not -180 <= longitude <= 180:
            raise ValueError("Invalid longitude")

        if speed < 0:
            raise ValueError("Invalid speed")

        timestamp = datetime.fromisoformat(event["timestamp"])

        if timestamp.tzinfo is None:
            raise ValueError("Timestamp requires timezone")

        timestamp = timestamp.astimezone(timezone.utc)
        timestamp = timestamp.isoformat(timespec="microseconds").replace("+00:00", "Z")

        item = {
            "busId": bus_id,
            "routeId": route_id,
            "latitude": latitude,
            "longitude": longitude,
            "speed": speed,
            "timestamp": timestamp
        }

        for key in ["heading", "distM", "distToNextStopM"]:
            if event.get(key) is not None:
                item[key] = number(event[key])

        if isinstance(event.get("nextStop"), str):
            item["nextStop"] = event["nextStop"]

    except (KeyError, ValueError, TypeError, InvalidOperation) as error:
        return {
            "statusCode": 400,
            "message": str(error)
        }

    try:
        table.put_item(
            Item=item,
            ConditionExpression="attribute_not_exists(#id) OR #ts < :ts",
            ExpressionAttributeNames={
                "#id": "busId",
                "#ts": "timestamp"
            },
            ExpressionAttributeValues={
                ":ts": timestamp
            }
        )

    except ClientError as error:
        if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return {
                "statusCode": 409,
                "message": "Old or duplicate GPS data"
            }
        raise

    print(json.dumps({
        "event": "gps_saved",
        "busId": bus_id,
        "timestamp": timestamp
    }))

    broadcast_function = os.environ.get("BROADCAST_FUNCTION")

    if broadcast_function:
        try:
            response = boto3.client("lambda").invoke(
                FunctionName=broadcast_function,
                InvocationType="Event",
                Payload=json.dumps(
                    {"location": item},
                    default=float,
                    ensure_ascii=False
                ).encode("utf-8")
            )

            print(json.dumps({
                "event": "broadcast_queued",
                "busId": bus_id,
                "statusCode": response["StatusCode"]
            }))

        except ClientError as error:
            print(json.dumps({
                "event": "broadcast_enqueue_failed",
                "busId": bus_id,
                "error": error.response["Error"]["Code"]
            }))
            raise

    return {
        "statusCode": 200,
        "message": "Bus location updated successfully",
        "busId": bus_id
    }
