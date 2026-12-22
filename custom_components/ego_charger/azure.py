"""The few Azure answers a charger needs before it sends its readings. No Home Assistant code here."""
import json
import re
import time

HOST = "global.azure-devices-provisioning.net"  # also handed out as the hub to connect to
PUT = "$dps/registrations/PUT/"
GET = "$dps/registrations/GET/"
EGO_ID = re.compile(r"584348[0-9A-F]{14}")  # hex of "XCH" and 7 more bytes


def is_ego(client_id):
    return EGO_ID.fullmatch(client_id) is not None


def registration_reply(topic, client_id, tag=""):
    """Answer to a registration message -> (topic, JSON text), or None.

    tag is added to the reply topic. Through a shared broker it says who the reply is for.
    """
    m = re.search(r"\$rid=([^&]*)", topic)
    rid = m[1] if m else "1"
    if topic.startswith(PUT):
        return (f"$dps/registrations/res/202/?$rid={rid}&retry-after=3{tag}",
                json.dumps({"operationId": f"4.local.{client_id}", "status": "assigning"}))
    if topic.startswith(GET):
        now = time.strftime("%Y-%m-%dT%H:%M:%S.0000000Z", time.gmtime())
        return (f"$dps/registrations/res/200/?$rid={rid}{tag}", json.dumps({
            "operationId": f"4.local.{client_id}", "status": "assigned",
            "registrationState": {
                "registrationId": client_id, "createdDateTimeUtc": now, "assignedHub": HOST,
                "deviceId": client_id, "status": "assigned", "substatus": "initialAssignment",
                "lastUpdatedDateTimeUtc": now, "etag": "local"}}))
    return None
