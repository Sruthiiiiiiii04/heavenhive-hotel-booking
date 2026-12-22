"""Optional AWS integration (DynamoDB & SNS) for Heavenhive - Blissful Abodes.

Local development works completely without AWS credentials.
On EC2, attach an IAM role with least-privilege permissions for DynamoDB and SNS.
Never hardcode AWS access keys or secret keys in source code.
"""

import logging
from decimal import Decimal
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


def _get_boto3():
    """Lazy-import boto3 so local dev still works even if boto3 is absent."""
    import boto3  # noqa: PLC0415
    return boto3


class AWSNotificationService:
    """Publishes booking lifecycle notifications to Amazon SNS when enabled."""

    def __init__(self, enabled: bool, region: str, topic_arn: str):
        self.enabled = bool(enabled and topic_arn)
        self.region = region
        self.topic_arn = topic_arn
        self._client = None

    @property
    def client(self):
        if not self.enabled:
            return None
        if self._client is None:
            boto3 = _get_boto3()
            self._client = boto3.client("sns", region_name=self.region)
        return self._client

    def publish_event(self, subject: str, message: str) -> bool:
        """Send an SNS notification if AWS_MODE and SNS_TOPIC_ARN are configured."""
        if not self.enabled:
            logger.debug("SNS disabled; skipping notification: %s", subject)
            return False
        try:
            self.client.publish(
                TopicArn=self.topic_arn,
                Subject=subject[:100],
                Message=message,
            )
            logger.info("Published SNS notification: %s", subject)
            return True
        except Exception as exc:  # pragma: no cover - requires live AWS
            logger.error("Failed to publish SNS notification: %s", exc)
            return False


class DynamoDBRepository:
    """Optional Amazon DynamoDB adapter matching the SQLite repository interface.

    Table schemas (partition keys):
      - rooms:    room_id (S)
      - guests:   guest_id (S)
      - bookings: booking_id (S)  [GSI recommended: room_id + check_in]
      - admins:   username (S)
    """

    def __init__(
        self,
        region: str,
        rooms_table: str,
        guests_table: str,
        bookings_table: str,
        admins_table: str,
    ):
        boto3 = _get_boto3()
        self.region = region
        self.dynamodb = boto3.resource("dynamodb", region_name=region)
        self.rooms_table = self.dynamodb.Table(rooms_table)
        self.guests_table = self.dynamodb.Table(guests_table)
        self.bookings_table = self.dynamodb.Table(bookings_table)
        self.admins_table = self.dynamodb.Table(admins_table)

    @staticmethod
    def _to_dynamo_value(val: Any) -> Any:
        if isinstance(val, float):
            return Decimal(str(val))
        return val

    def put_room(self, room: Dict[str, Any]) -> None:
        item = {k: self._to_dynamo_value(v) for k, v in room.items()}
        self.rooms_table.put_item(Item=item)

    def put_guest(self, guest: Dict[str, Any]) -> None:
        item = {k: self._to_dynamo_value(v) for k, v in guest.items()}
        self.guests_table.put_item(Item=item)

    def put_booking(self, booking: Dict[str, Any]) -> None:
        item = {k: self._to_dynamo_value(v) for k, v in booking.items()}
        self.bookings_table.put_item(Item=item)

    def get_room(self, room_id: str) -> Optional[Dict[str, Any]]:
        resp = self.rooms_table.get_item(Key={"room_id": str(room_id)})
        return resp.get("Item")

    def list_rooms(self) -> List[Dict[str, Any]]:
        resp = self.rooms_table.scan()
        return resp.get("Items", [])
