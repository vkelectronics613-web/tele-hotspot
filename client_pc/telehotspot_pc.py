"""
TeleHotspot PC Client
Connects your PC to your POCO 5G phone from anywhere in the world.
Includes automatic Windows System Proxy integration.
"""

import asyncio
import json
import logging
import os
import sys
import threading
import tkinter as tk
from tkinter import ttk, messagebox
import winreg
import websockets

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

LOCAL_PROXY_PORT = 8889

# Windows Registry Proxy Manager
class WindowsProxyManager:
    REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"

    @classmethod
    def enable_proxy(cls, proxy_server=f"127.0.0.1:{LOCAL_PROXY_PORT}"):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, cls.REG_PATH, 0, winreg.KEY_WRITE) as key:
                winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, 1)
                winreg.SetValueEx(key, "ProxyServer", 0, winreg.REG_SZ, proxy_server)
            logging.info(f"Windows system proxy enabled -> {proxy_server}")
            return True
        except Exception as e:
            logging.error(f"Failed to enable Windows proxy: {e}")
            return False

    @classmethod
    def disable_proxy(cls):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, cls.REG_PATH, 0, winreg.KEY_WRITE) as key:
                winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, 0)
            logging.info("Windows system proxy disabled.")
            return True
        except Exception as e:
            logging.error(f"Failed to disable Windows proxy: {e}")
            return False


class TeleHotspotTunnel:
    def __init__(self, relay_url, room_id, password, on_status, on_stats):
        self.relay_url = relay_url
        self.room_id = room_id.strip().upper()
        self.password = password.strip()
        self.on_status = on_status
        self.on_stats = on_stats
        
        self.ws = None
        self.is_running = False
        self.loop = None
        self.stream_counter = 0
        self.active_streams = {} # stream_id: (reader, writer)
        self.stream_locks = {}
        
        self.bytes_up = 0
        self.bytes_down = 0

    def start_tunnel(self):
        self.is_running = True
        self.thread = threading.Thread(target=self._run_event_loop, daemon=True)
        self.thread.start()

    def _run_event_loop(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        self.loop.run_until_complete(self._main())

    async def _main(self):
        try:
            self.on_status("Connecting to Relay...", False)
            self.ws = await websockets.connect(
                self.relay_url,
                max_size=10 * 1024 * 1024,
                ping_interval=20,
                ping_timeout=20
            )

            # Handshake
            handshake = json.dumps({
                "role": "client",
                "room_id": self.room_id,
                "password": self.password,
            })
            await self.ws.send(handshake)

            raw_resp = await asyncio.wait_for(self.ws.recv(), timeout=10)
            resp = json.loads(raw_resp)
            if resp.get("status") != "ready":
                self.on_status(f"Error: {resp.get('message', 'Failed to connect')}", False)
                await self.ws.close()
                return

            self.on_status(f"Connected to POCO 5G! 🚀 ({self.room_id})", True)
            WindowsProxyManager.enable_proxy()

            # Start local HTTP proxy server
            proxy_server = await asyncio.start_server(
                self._handle_local_proxy_client,
                "127.0.0.1",
                LOCAL_PROXY_PORT
            )

            # Listen on WebSocket in background
            ws_task = asyncio.create_task(self._listen_websocket())
            
            async with proxy_server:
                await ws_task

        except Exception as e:
            self.on_status(f"Disconnected: {e}", False)
        finally:
            self.stop_tunnel()

    async def _listen_websocket(self):
        try:
            async for raw_msg in self.ws:
                if isinstance(raw_msg, str):
                    msg = json.loads(raw_msg)
                    mtype = msg.get("type")
                    stream_id = msg.get("stream_id")
                    if mtype == "connect_resp":
                        event = self.stream_locks.get(stream_id)
                        if event:
                            event.set()
                    elif mtype == "host_disconnected":
                        self.on_status("POCO phone went offline!", False)
                        break
                elif isinstance(raw_msg, bytes):
                    # Format from relay: [4-byte stream_id][data]
                    if len(raw_msg) >= 4:
                        stream_id = int.from_bytes(raw_msg[0:4], 'big')
                        payload = raw_msg[4:]
                        self.bytes_down += len(payload)
                        self.on_stats(self.bytes_up, self.bytes_down)

                        stream = self.active_streams.get(stream_id)
                        if stream:
                            _, writer = stream
                            try:
                                writer.write(payload)
                                await writer.drain()
                            except Exception:
                                pass
        except Exception:
            pass

    async def _handle_local_proxy_client(self, reader, writer):
        self.stream_counter += 1
        stream_id = self.stream_counter

        try:
            # Read HTTP request header
            line = await reader.readline()
            if not line:
                writer.close()
                return

            req_line = line.decode('utf-8', errors='ignore')
            parts = req_line.split()
            if len(parts) < 2:
                writer.close()
                return

            method, target = parts[0], parts[1]

            # Parse target host and port
            if method.upper() == "CONNECT":
                # HTTPS tunneling
                if ":" in target:
                    host, port = target.split(":")
                    port = int(port)
                else:
                    host, port = target, 443

                # Drain the rest of the HTTP CONNECT request headers
                while True:
                    hdr = await reader.readline()
                    if hdr == b"\r\n" or not hdr:
                        break
            else:
                # Plain HTTP proxy
                if target.startswith("http://"):
                    target = target[7:]
                slash_idx = target.find("/")
                host_port = target[:slash_idx] if slash_idx != -1 else target
                if ":" in host_port:
                    host, port = host_port.split(":")
                    port = int(port)
                else:
                    host, port = host_port, 80

            # Request phone to open TCP connection to host:port
            connect_event = asyncio.Event()
            self.stream_locks[stream_id] = connect_event
            self.active_streams[stream_id] = (reader, writer)

            await self.ws.send(json.dumps({
                "type": "connect_req",
                "stream_id": stream_id,
                "host": host,
                "port": port
            }))

            # Wait for phone response
            try:
                await asyncio.wait_for(connect_event.wait(), timeout=10)
            except asyncio.TimeoutError:
                writer.close()
                return

            if method.upper() == "CONNECT":
                # Send 200 OK back to browser
                writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                await writer.drain()
            else:
                # Re-send original request line and headers
                await self.ws.send(stream_id.to_bytes(4, 'big') + line)

            # Stream data from local browser -> Phone over 5G
            while self.is_running:
                data = await reader.read(16384)
                if not data:
                    break
                self.bytes_up += len(data)
                self.on_stats(self.bytes_up, self.bytes_down)
                # Send binary: [4-byte stream_id][data]
                await self.ws.send(stream_id.to_bytes(4, 'big') + data)

        except Exception:
            pass
        finally:
            self.active_streams.pop(stream_id, None)
            self.stream_locks.pop(stream_id, None)
            try:
                if self.ws:
                    await self.ws.send(json.dumps({"type": "close_req", "stream_id": stream_id}))
            except Exception:
                pass
            writer.close()

    def stop_tunnel(self):
        self.is_running = False
        WindowsProxyManager.disable_proxy()
        if self.ws and self.loop and self.ws.open:
            asyncio.run_coroutine_threadsafe(self.ws.close(), self.loop)
        self.on_status("Disconnected", False)


# Modern Dark Mode UI for PC
class TeleHotspotApp:
    def __init__(self, root):
        self.root = root
        self.root.title("TeleHotspot - 5G Anywhere")
        self.root.geometry("450x520")
        self.root.resizable(False, False)
        self.root.configure(bg="#0F172A")

        self.tunnel = None

        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self):
        # Header
        header_frame = tk.Frame(self.root, bg="#0F172A")
        header_frame.pack(fill="x", padx=20, pady=(20, 10))

        title = tk.Label(header_frame, text="⚡ TeleHotspot 5G", font=("Segoe UI", 18, "bold"), fg="#38BDF8", bg="#0F172A")
        title.pack(anchor="w")

        subtitle = tk.Label(header_frame, text="Route all PC internet through your POCO M4 5G", font=("Segoe UI", 10), fg="#94A3B8", bg="#0F172A")
        subtitle.pack(anchor="w")

        # Status Card
        self.status_card = tk.Frame(self.root, bg="#1E293B", highlightthickness=1, highlightbackground="#334155")
        self.status_card.pack(fill="x", padx=20, pady=10)

        self.status_dot = tk.Canvas(self.status_card, width=12, height=12, bg="#1E293B", highlightthickness=0)
        self.status_dot.pack(side="left", padx=(15, 8), pady=12)
        self.dot_item = self.status_dot.create_oval(1, 1, 11, 11, fill="#EF4444", outline="")

        self.status_label = tk.Label(self.status_card, text="Disconnected (Not using 5G)", font=("Segoe UI", 11, "bold"), fg="#F8FAFC", bg="#1E293B")
        self.status_label.pack(side="left", pady=12)

        # Settings Card
        form_frame = tk.Frame(self.root, bg="#1E293B", padx=15, pady=15)
        form_frame.pack(fill="x", padx=20, pady=10)

        tk.Label(form_frame, text="Hotspot Room Code:", font=("Segoe UI", 10), fg="#94A3B8", bg="#1E293B").pack(anchor="w")
        self.room_entry = tk.Entry(form_frame, font=("Segoe UI", 11), bg="#0F172A", fg="#FFFFFF", insertbackground="#FFFFFF", relief="flat")
        self.room_entry.insert(0, "POCO-5G-1")
        self.room_entry.pack(fill="x", pady=(2, 10), ipady=4)

        tk.Label(form_frame, text="Password:", font=("Segoe UI", 10), fg="#94A3B8", bg="#1E293B").pack(anchor="w")
        self.pass_entry = tk.Entry(form_frame, font=("Segoe UI", 11), show="•", bg="#0F172A", fg="#FFFFFF", insertbackground="#FFFFFF", relief="flat")
        self.pass_entry.insert(0, "123456")
        self.pass_entry.pack(fill="x", pady=(2, 10), ipady=4)

        tk.Label(form_frame, text="Relay Server URL:", font=("Segoe UI", 10), fg="#94A3B8", bg="#1E293B").pack(anchor="w")
        self.relay_entry = tk.Entry(form_frame, font=("Segoe UI", 11), bg="#0F172A", fg="#FFFFFF", insertbackground="#FFFFFF", relief="flat")
        self.relay_entry.insert(0, "wss://telehotspot-relay.onrender.com")
        self.relay_entry.pack(fill="x", pady=(2, 5), ipady=4)

        # Big Connect Button
        self.btn_connect = tk.Button(
            self.root, 
            text="CONNECT TO POCO 5G", 
            font=("Segoe UI", 13, "bold"), 
            bg="#0284C7", 
            fg="#FFFFFF", 
            activebackground="#0369A1",
            activeforeground="#FFFFFF",
            relief="flat", 
            cursor="hand2",
            command=self._toggle_connection
        )
        self.btn_connect.pack(fill="x", padx=20, pady=15, ipady=8)

        # Stats bar
        self.stats_label = tk.Label(self.root, text="⬇ Down: 0 KB   |   ⬆ Up: 0 KB", font=("Segoe UI", 10), fg="#64748B", bg="#0F172A")
        self.stats_label.pack(pady=5)

    def _toggle_connection(self):
        if self.tunnel and self.tunnel.is_running:
            self.tunnel.stop_tunnel()
            self.tunnel = None
            self._update_status_ui("Disconnected", False)
        else:
            room = self.room_entry.get().strip()
            pw = self.pass_entry.get().strip()
            relay = self.relay_entry.get().strip()

            if not room:
                messagebox.showerror("Error", "Please enter the Hotspot Room Code")
                return

            self.tunnel = TeleHotspotTunnel(
                relay_url=relay,
                room_id=room,
                password=pw,
                on_status=lambda msg, ok: self.root.after(0, self._update_status_ui, msg, ok),
                on_stats=lambda up, down: self.root.after(0, self._update_stats_ui, up, down)
            )
            self.tunnel.start_tunnel()

    def _update_status_ui(self, message, is_connected):
        self.status_label.config(text=message)
        if is_connected:
            self.status_dot.itemconfig(self.dot_item, fill="#10B981") # Green
            self.status_card.config(highlightbackground="#10B981")
            self.btn_connect.config(text="DISCONNECT", bg="#EF4444", activebackground="#DC2626")
            self.room_entry.config(state="disabled")
            self.pass_entry.config(state="disabled")
            self.relay_entry.config(state="disabled")
        else:
            self.status_dot.itemconfig(self.dot_item, fill="#EF4444") # Red
            self.status_card.config(highlightbackground="#334155")
            self.btn_connect.config(text="CONNECT TO POCO 5G", bg="#0284C7", activebackground="#0369A1")
            self.room_entry.config(state="normal")
            self.pass_entry.config(state="normal")
            self.relay_entry.config(state="normal")

    def _update_stats_ui(self, up, down):
        def fmt(b):
            if b < 1024: return f"{b} B"
            if b < 1024*1024: return f"{b/1024:.1f} KB"
            if b < 1024*1024*1024: return f"{b/(1024*1024):.1f} MB"
            return f"{b/(1024*1024*1024):.2f} GB"
        self.stats_label.config(text=f"⬇ Down: {fmt(down)}   |   ⬆ Up: {fmt(up)}")

    def _on_close(self):
        if self.tunnel and self.tunnel.is_running:
            self.tunnel.stop_tunnel()
        WindowsProxyManager.disable_proxy()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = TeleHotspotApp(root)
    root.mainloop()
