#!/usr/bin/env python3
import http.server
import socketserver
import os

PORT = 8080

class StatsHandler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/':
            self.send_response(200)
            self.send_header('Content-type', 'text/html')
            self.end_headers()
            
            html = """
            <!DOCTYPE html>
            <html>
            <head>
                <title>Belabox Stream Health</title>
                <meta http-equiv="refresh" content="2">
                <style>
                    body {
                        background-color: #0d1117;
                        color: #00ff00;
                        font-family: 'Courier New', Courier, monospace;
                        margin: 20px;
                    }
                    h2 {
                        color: #58a6ff;
                        border-bottom: 1px solid #30363d;
                        padding-bottom: 5px;
                    }
                    pre {
                        background-color: #161b22;
                        padding: 15px;
                        border-radius: 5px;
                        overflow-x: auto;
                        white-space: pre-wrap;
                        border: 1px solid #30363d;
                    }
                </style>
            </head>
            <body>
                <h1>📡 Belabox Stream Health Dashboard</h1>
                
                <h2>📥 Incoming Connection (SRTLA)</h2>
                <pre>{srtla_stats}</pre>
                
                <h2>📤 Outgoing Connection (FFmpeg)</h2>
                <pre>{ffmpeg_stats}</pre>
            </body>
            </html>
            """
            
            srtla_stats = "Waiting for data..."
            if os.path.exists('/tmp/srtla_stats.log'):
                try:
                    with open('/tmp/srtla_stats.log', 'r') as f:
                        lines = f.readlines()[-25:]
                        if lines:
                            srtla_stats = "".join(lines)
                except Exception as e:
                    srtla_stats = f"Error reading logs: {e}"
                    
            ffmpeg_stats = "Waiting for data..."
            if os.path.exists('/tmp/ffmpeg_stats.log'):
                try:
                    with open('/tmp/ffmpeg_stats.log', 'r') as f:
                        content = f.read().replace('\r', '\n')
                        lines = content.splitlines(True)[-10:]
                        if lines:
                            ffmpeg_stats = "".join(lines)
                except Exception as e:
                    ffmpeg_stats = f"Error reading logs: {e}"
            
            self.wfile.write(html.format(
                srtla_stats=srtla_stats, 
                ffmpeg_stats=ffmpeg_stats
            ).encode('utf-8'))
        else:
            self.send_error(404)

class ReusableTCPServer(socketserver.TCPServer):
    allow_reuse_address = True

if __name__ == "__main__":
    with ReusableTCPServer(("", PORT), StatsHandler) as httpd:
        print(f"Serving stats dashboard on port {PORT}")
        httpd.serve_forever()
