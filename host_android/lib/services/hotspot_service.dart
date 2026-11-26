import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';
import 'package:web_socket_channel/web_socket_channel.dart';
import 'package:wakelock_plus/wakelock_plus.dart';

typedef StatusCallback = void Function(String status, bool isConnected, int clientCount);
typedef StatsCallback = void Function(int bytesUp, int bytesDown);

class HotspotService {
  WebSocketChannel? _channel;
  StreamSubscription? _subscription;
  bool _isRunning = false;
  
  final Map<String, Socket> _activeSockets = {}; // key: "clientId_streamId"
  
  int _totalBytesUp = 0;
  int _totalBytesDown = 0;
  int _clientCount = 0;

  bool get isRunning => _isRunning;

  Future<void> start({
    required String relayUrl,
    required String roomId,
    required String password,
    required StatusCallback onStatus,
    required StatsCallback onStats,
  }) async {
    if (_isRunning) return;

    try {
      onStatus("Connecting to Relay...", false, 0);
      
      final uri = Uri.parse(relayUrl);
      _channel = WebSocketChannel.connect(uri);
      await _channel!.ready;

      // Enable Wakelock to keep CPU alive during screen lock
      try {
        await WakelockPlus.enable();
      } catch (_) {}

      // Send host registration
      final handshake = jsonEncode({
        "role": "host",
        "room_id": roomId.trim().toUpperCase(),
        "password": password.trim(),
      });
      _channel!.sink.add(handshake);

      _isRunning = true;

      _subscription = _channel!.stream.listen(
        (message) {
          if (message is String) {
            _handleTextMessage(message, onStatus, onStats);
          } else if (message is List<int>) {
            _handleBinaryMessage(Uint8List.fromList(message), onStats);
          }
        },
        onError: (error) {
          _cleanup("Connection error: $error", onStatus);
        },
        onDone: () {
          _cleanup("Disconnected from Relay", onStatus);
        },
        cancelOnError: true,
      );
    } catch (e) {
      _cleanup("Failed to start: $e", onStatus);
    }
  }

  void _handleTextMessage(String raw, StatusCallback onStatus, StatsCallback onStats) {
    try {
      final data = jsonDecode(raw);
      final type = data["type"];

      if (data["status"] == "ready") {
        onStatus("Online - Jio 5G Hotspot Active! 🚀", true, _clientCount);
      } else if (type == "client_joined") {
        _clientCount = data["total_clients"] ?? (_clientCount + 1);
        onStatus("Online - Jio 5G Hotspot Active! 🚀", true, _clientCount);
      } else if (type == "client_left") {
        _clientCount = data["total_clients"] ?? (_clientCount > 0 ? _clientCount - 1 : 0);
        onStatus("Online - Jio 5G Hotspot Active! 🚀", true, _clientCount);
      } else if (type == "connect_req") {
        // Client wants to open a TCP connection to a target host:port
        final String clientId = data["client_id"];
        final int streamId = data["stream_id"];
        final String targetHost = data["host"];
        final int targetPort = data["port"];
        _handleTcpConnect(clientId, streamId, targetHost, targetPort, onStats);
      } else if (type == "close_req") {
        final String clientId = data["client_id"];
        final int streamId = data["stream_id"];
        final key = "${clientId}_$streamId";
        _activeSockets[key]?.destroy();
        _activeSockets.remove(key);
      }
    } catch (e) {
      // Ignore malformed text
    }
  }

  Future<void> _handleTcpConnect(
    String clientId, 
    int streamId, 
    String host, 
    int port, 
    StatsCallback onStats
  ) async {
    final key = "${clientId}_$streamId";
    try {
      final socket = await Socket.connect(host, port, timeout: const Duration(seconds: 10));
      _activeSockets[key] = socket;

      // Notify client that connection succeeded
      _channel?.sink.add(jsonEncode({
        "client_id": clientId,
        "type": "connect_resp",
        "stream_id": streamId,
        "success": true,
      }));

      // Listen for incoming bytes from the internet via Jio 5G
      socket.listen(
        (data) {
          _totalBytesDown += data.length;
          onStats(_totalBytesUp, _totalBytesDown);

          // Package binary: [clientId len 2B][clientId][streamId 4B][data]
          final cidBytes = utf8.encode(clientId);
          final byteData = ByteData(2 + cidBytes.length + 4 + data.length);
          byteData.setUint16(0, cidBytes.length);
          for (int i = 0; i < cidBytes.length; i++) {
            byteData.setUint8(2 + i, cidBytes[i]);
          }
          final streamOffset = 2 + cidBytes.length;
          byteData.setUint32(streamOffset, streamId);
          for (int i = 0; i < data.length; i++) {
            byteData.setUint8(streamOffset + 4 + i, data[i]);
          }

          _channel?.sink.add(byteData.buffer.asUint8List());
        },
        onError: (_) {
          _closeSocket(key, clientId, streamId);
        },
        onDone: () {
          _closeSocket(key, clientId, streamId);
        },
        cancelOnError: true,
      );
    } catch (e) {
      // Failed to connect to target
      _channel?.sink.add(jsonEncode({
        "client_id": clientId,
        "type": "connect_resp",
        "stream_id": streamId,
        "success": false,
        "error": e.toString(),
      }));
    }
  }

  void _handleBinaryMessage(Uint8List raw, StatsCallback onStats) {
    // Format received from relay:
    // [2-byte clientId len][clientId][4-byte streamId][payload]
    if (raw.length < 6) return;
    final byteData = ByteData.sublistView(raw);
    final cidLen = byteData.getUint16(0);
    if (raw.length < 2 + cidLen + 4) return;

    final clientId = utf8.decode(raw.sublist(2, 2 + cidLen));
    final streamId = byteData.getUint32(2 + cidLen);
    final payload = raw.sublist(2 + cidLen + 4);

    _totalBytesUp += payload.length;
    onStats(_totalBytesUp, _totalBytesDown);

    final key = "${clientId}_$streamId";
    _activeSockets[key]?.add(payload);
  }

  void _closeSocket(String key, String clientId, int streamId) {
    _activeSockets[key]?.destroy();
    _activeSockets.remove(key);
    _channel?.sink.add(jsonEncode({
      "client_id": clientId,
      "type": "close_resp",
      "stream_id": streamId,
    }));
  }

  void stop(StatusCallback onStatus) {
    _cleanup("Hotspot Stopped", onStatus);
  }

  void _cleanup(String statusMsg, StatusCallback onStatus) {
    _isRunning = false;
    _subscription?.cancel();
    _subscription = null;
    _channel?.sink.close();
    _channel = null;

    for (final s in _activeSockets.values) {
      s.destroy();
    }
    _activeSockets.clear();
    _clientCount = 0;

    try {
      WakelockPlus.disable();
    } catch (_) {}

    onStatus(statusMsg, false, 0);
  }
}
