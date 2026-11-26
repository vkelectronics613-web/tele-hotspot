"""
TeleHotspot Relay Server
Multiplexed secure bridge between mobile phone (exit node) and remote PC clients.
"""

import asyncio
import json
import logging
import os
import sys
import websockets

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)]
)

PORT = int(os.environ.get("PORT", 8765))

# Room store:
# {
#   "room_id": {
#       "password": str,
#       "host_ws": WebSocketServerProtocol,
#       "clients": {client_id: WebSocketServerProtocol}
#   }
# }
ROOMS = {}

async def handle_connection(websocket):
    client_id = f"cli_{id(websocket)}"
    role = None
    room_id = None

    try:
        # First message must be registration handshake
        raw_handshake = await asyncio.wait_for(websocket.recv(), timeout=15)
        handshake = json.loads(raw_handshake)
        
        role = handshake.get("role")  # "host" or "client"
        room_id = handshake.get("room_id", "").strip().upper()
        password = handshake.get("password", "").strip()

        if not room_id:
            await websocket.send(json.dumps({"status": "error", "message": "Room ID required"}))
            return

        if role == "host":
            # Phone registering as Host
            ROOMS[room_id] = {
                "password": password,
                "host_ws": websocket,
                "clients": {}
            }
            logging.info(f"📱 Host registered for room: [{room_id}]")
            await websocket.send(json.dumps({
                "status": "ready",
                "role": "host",
                "room_id": room_id,
                "message": f"Hotspot room [{room_id}] is now online!"
            }))

            # Listen for messages from Host and dispatch to target client
            async for raw_msg in websocket:
                if isinstance(raw_msg, str):
                    msg = json.loads(raw_msg)
                    target_cid = msg.get("client_id")
                    if target_cid and room_id in ROOMS and target_cid in ROOMS[room_id]["clients"]:
                        client_ws = ROOMS[room_id]["clients"][target_cid]
                        await client_ws.send(raw_msg)
                elif isinstance(raw_msg, bytes):
                    # Binary format: [2-byte client_id len][client_id][stream_id 4 bytes][data]
                    cid_len = int.from_bytes(raw_msg[0:2], 'big')
                    target_cid = raw_msg[2:2+cid_len].decode('utf-8')
                    payload = raw_msg[2+cid_len:]
                    if room_id in ROOMS and target_cid in ROOMS[room_id]["clients"]:
                        await ROOMS[room_id]["clients"][target_cid].send(payload)

        elif role == "client":
            # PC registering as Client
            if room_id not in ROOMS or ROOMS[room_id]["host_ws"] is None:
                await websocket.send(json.dumps({
                    "status": "error", 
                    "message": f"Hotspot [{room_id}] is offline or not found. Check phone!"
                }))
                return

            if ROOMS[room_id]["password"] and ROOMS[room_id]["password"] != password:
                await websocket.send(json.dumps({"status": "error", "message": "Incorrect password for this Hotspot"}))
                return

            ROOMS[room_id]["clients"][client_id] = websocket
            host_ws = ROOMS[room_id]["host_ws"]
            logging.info(f"💻 Client [{client_id}] connected to room [{room_id}]")

            await websocket.send(json.dumps({
                "status": "ready",
                "role": "client",
                "client_id": client_id,
                "room_id": room_id,
                "message": f"Connected to Hotspot [{room_id}]"
            }))

            # Notify host that a new client joined
            await host_ws.send(json.dumps({
                "type": "client_joined",
                "client_id": client_id,
                "total_clients": len(ROOMS[room_id]["clients"])
            }))

            # Listen for messages from Client and dispatch to Host
            async for raw_msg in websocket:
                if isinstance(raw_msg, str):
                    msg = json.loads(raw_msg)
                    msg["client_id"] = client_id
                    await host_ws.send(json.dumps(msg))
                elif isinstance(raw_msg, bytes):
                    # Attach client_id header for host
                    cid_bytes = client_id.encode('utf-8')
                    header = len(cid_bytes).to_bytes(2, 'big') + cid_bytes
                    await host_ws.send(header + raw_msg)

    except (websockets.exceptions.ConnectionClosed, asyncio.TimeoutError):
        pass
    except Exception as e:
        logging.error(f"Error handling connection: {e}")
    finally:
        # Cleanup
        if role == "host" and room_id in ROOMS:
            logging.info(f"📱 Host disconnected from room: [{room_id}]")
            # Notify all connected clients
            for cid, cws in list(ROOMS[room_id]["clients"].items()):
                try:
                    await cws.send(json.dumps({"type": "host_disconnected", "message": "Phone Hotspot disconnected."}))
                except Exception:
                    pass
            del ROOMS[room_id]
        elif role == "client" and room_id in ROOMS:
            if client_id in ROOMS[room_id]["clients"]:
                del ROOMS[room_id]["clients"][client_id]
                logging.info(f"💻 Client [{client_id}] left room [{room_id}]")
                if ROOMS[room_id]["host_ws"]:
                    try:
                        await ROOMS[room_id]["host_ws"].send(json.dumps({
                            "type": "client_left",
                            "client_id": client_id,
                            "total_clients": len(ROOMS[room_id]["clients"])
                        }))
                    except Exception:
                        pass

async def main():
    logging.info(f"🚀 TeleHotspot Relay Server starting on port {PORT}...")
    async with websockets.serve(
        handle_connection, 
        "0.0.0.0", 
        PORT, 
        max_size=10 * 1024 * 1024,
        ping_interval=20,
        ping_timeout=20
    ):
        await asyncio.Future()  # run forever

if __name__ == "__main__":
    asyncio.run(main())
