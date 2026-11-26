import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'services/hotspot_service.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  SystemChrome.setPreferredOrientations([DeviceOrientation.portraitUp]);
  runApp(const TeleHotspotApp());
}

class TeleHotspotApp extends StatelessWidget {
  const TeleHotspotApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'TeleHotspot 5G',
      debugShowCheckedModeBanner: false,
      theme: ThemeData.dark().copyWith(
        scaffoldBackgroundColor: const Color(0xFF0F172A), // Slate 900
        colorScheme: const ColorScheme.dark(
          primary: Color(0xFF38BDF8), // Cyan/Sky blue
          secondary: Color(0xFF818CF8), // Indigo
          surface: Color(0xFF1E293B), // Slate 800
        ),
      ),
      home: const HotspotHomeScreen(),
    );
  }
}

class HotspotHomeScreen extends StatefulWidget {
  const HotspotHomeScreen({super.key});

  @override
  State<HotspotHomeScreen> createState() => _HotspotHomeScreenState();
}

class _HotspotHomeScreenState extends State<HotspotHomeScreen> {
  final _service = HotspotService();

  final _relayController = TextEditingController(text: 'wss://telehotspot-relay.onrender.com');
  final _roomController = TextEditingController(text: 'POCO-5G-1');
  final _passwordController = TextEditingController(text: '123456');

  String _statusText = 'Ready to Broadcast 5G';
  bool _isConnected = false;
  int _clientCount = 0;
  int _bytesUp = 0;
  int _bytesDown = 0;

  void _toggleHotspot() async {
    if (_service.isRunning) {
      _service.stop((status, isConn, count) {
        setState(() {
          _statusText = status;
          _isConnected = isConn;
          _clientCount = count;
        });
      });
    } else {
      await _service.start(
        relayUrl: _relayController.text.trim(),
        roomId: _roomController.text.trim(),
        password: _passwordController.text.trim(),
        onStatus: (status, isConn, count) {
          setState(() {
            _statusText = status;
            _isConnected = isConn;
            _clientCount = count;
          });
        },
        onStats: (up, down) {
          setState(() {
            _bytesUp = up;
            _bytesDown = down;
          });
        },
      );
    }
  }

  String _formatBytes(int bytes) {
    if (bytes < 1024) return '$bytes B';
    if (bytes < 1024 * 1024) return '${(bytes / 1024).toStringAsFixed(1)} KB';
    if (bytes < 1024 * 1024 * 1024) return '${(bytes / (1024 * 1024)).toStringAsFixed(1)} MB';
    return '${(bytes / (1024 * 1024 * 1024)).toStringAsFixed(2)} GB';
  }

  void _showPocoTipsDialog() {
    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        backgroundColor: const Color(0xFF1E293B),
        title: const Text('⚡ POCO / MIUI Settings'),
        content: const Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('To keep 5G sharing 24/7 with the screen locked:'),
            SizedBox(height: 10),
            Text('1. Go to Recent Apps screen'),
            Text('2. Hold TeleHotspot card and tap 🔒 Lock'),
            Text('3. App Info → Battery saver → No restrictions'),
            Text('4. App Info → Enable Autostart'),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('Got it!'),
          )
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Row(
          children: [
            Icon(Icons.wifi_tethering, color: Color(0xFF38BDF8)),
            SizedBox(width: 8),
            Text('TeleHotspot 5G', style: TextStyle(fontWeight: FontWeight.bold)),
          ],
        ),
        backgroundColor: Colors.transparent,
        elevation: 0,
        actions: [
          IconButton(
            icon: const Icon(Icons.info_outline, color: Colors.white70),
            tooltip: 'POCO Optimization Tips',
            onPressed: _showPocoTipsDialog,
          )
        ],
      ),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(20),
        child: Column(
          children: [
            // Status Card
            Container(
              padding: const EdgeInsets.all(16),
              decoration: BoxDecoration(
                color: const Color(0xFF1E293B),
                borderRadius: BorderRadius.circular(16),
                border: Border.all(
                  color: _isConnected ? const Color(0xFF10B981) : Colors.white12,
                  width: 1.5,
                ),
              ),
              child: Row(
                children: [
                  Container(
                    width: 14,
                    height: 14,
                    decoration: BoxDecoration(
                      color: _isConnected ? const Color(0xFF10B981) : Colors.redAccent,
                      shape: BoxShape.circle,
                      boxShadow: [
                        if (_isConnected)
                          BoxShadow(
                            color: const Color(0xFF10B981).withOpacity(0.6),
                            blurRadius: 10,
                            spreadRadius: 3,
                          ),
                      ],
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Text(
                      _statusText,
                      style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
                    ),
                  ),
                ],
              ),
            ),

            const SizedBox(height: 24),

            // Big Power Button
            GestureDetector(
              onTap: _toggleHotspot,
              child: Container(
                width: 150,
                height: 150,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  gradient: LinearGradient(
                    colors: _isConnected
                        ? [const Color(0xFFEF4444), const Color(0xFFDC2626)]
                        : [const Color(0xFF0284C7), const Color(0xFF38BDF8)],
                  ),
                  boxShadow: [
                    BoxShadow(
                      color: (_isConnected ? Colors.red : Colors.cyan).withOpacity(0.4),
                      blurRadius: 20,
                      spreadRadius: 4,
                    )
                  ],
                ),
                child: Column(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    Icon(
                      _isConnected ? Icons.power_settings_new : Icons.wifi_tethering,
                      size: 48,
                      color: Colors.white,
                    ),
                    const SizedBox(height: 6),
                    Text(
                      _isConnected ? 'STOP' : 'START',
                      style: const TextStyle(
                        fontSize: 18,
                        fontWeight: FontWeight.bold,
                        letterSpacing: 1.2,
                      ),
                    ),
                  ],
                ),
              ),
            ),

            const SizedBox(height: 30),

            // Live Stats Row
            Row(
              children: [
                Expanded(
                  child: _statCard('Connected', '$_clientCount Friends', Icons.people_outline, Colors.blueAccent),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: _statCard('Downloaded', _formatBytes(_bytesDown), Icons.download, Colors.greenAccent),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: _statCard('Uploaded', _formatBytes(_bytesUp), Icons.upload, Colors.orangeAccent),
                ),
              ],
            ),

            const SizedBox(height: 24),

            // Configuration Form
            Container(
              padding: const EdgeInsets.all(16),
              decoration: BoxDecoration(
                color: const Color(0xFF1E293B),
                borderRadius: BorderRadius.circular(16),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text('⚙️ Hotspot Credentials', style: TextStyle(fontWeight: FontWeight.bold, fontSize: 16)),
                  const SizedBox(height: 12),
                  TextField(
                    controller: _roomController,
                    enabled: !_isConnected,
                    decoration: const InputDecoration(
                      labelText: 'Hotspot Room Code (Give this to friends)',
                      prefixIcon: Icon(Icons.tag),
                      filled: true,
                      fillColor: Color(0xFF0F172A),
                    ),
                  ),
                  const SizedBox(height: 12),
                  TextField(
                    controller: _passwordController,
                    enabled: !_isConnected,
                    decoration: const InputDecoration(
                      labelText: 'Password',
                      prefixIcon: Icon(Icons.lock_outline),
                      filled: true,
                      fillColor: Color(0xFF0F172A),
                    ),
                  ),
                  const SizedBox(height: 12),
                  TextField(
                    controller: _relayController,
                    enabled: !_isConnected,
                    decoration: const InputDecoration(
                      labelText: 'Relay Server URL',
                      prefixIcon: Icon(Icons.dns_outlined),
                      filled: true,
                      fillColor: Color(0xFF0F172A),
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _statCard(String title, String value, IconData icon, Color color) {
    return Container(
      padding: const EdgeInsets.symmetric(vertical: 12, horizontal: 8),
      decoration: BoxDecoration(
        color: const Color(0xFF1E293B),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Column(
        children: [
          Icon(icon, color: color, size: 22),
          const SizedBox(height: 6),
          Text(title, style: const TextStyle(fontSize: 11, color: Colors.white60)),
          const SizedBox(height: 4),
          Text(value, style: const TextStyle(fontSize: 13, fontWeight: FontWeight.bold)),
        ],
      ),
    );
  }
}
