"""Proxy descartável de avaliação: captura apenas mensagens system do modelo."""
import http.client
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

entries = []
lock = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != '/capture':
            self.send_error(404)
            return
        with lock:
            data = json.dumps(entries, ensure_ascii=False).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if self.path == '/capture/reset':
            with lock:
                entries.clear()
            self.send_response(204)
            self.end_headers()
            return
        size = int(self.headers.get('Content-Length', '0'))
        body = self.rfile.read(size)
        if self.path == '/openai/v1/chat/completions':
            try:
                payload = json.loads(body)
                messages = payload['messages']
                captured = {'system': [m.get('content', '') for m in messages if m.get('role') == 'system'],
                            'last_user_starts_task': bool(messages and messages[-1].get('role') == 'user' and messages[-1].get('content', '').startswith('TASK: answer\n'))}
                with lock:
                    entries.append(captured)
            except (ValueError, KeyError, TypeError):
                self.send_error(400, 'Falha na captura')
                return
        conn = http.client.HTTPConnection('provider-fake', 8090, timeout=60)
        try:
            conn.request('POST', self.path, body=body, headers={'Content-Type': self.headers.get('Content-Type', 'application/json'), 'Authorization': self.headers.get('Authorization', '')})
            response = conn.getresponse()
            data = response.read()
            self.send_response(response.status)
            self.send_header('Content-Type', response.getheader('Content-Type', 'application/json'))
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        finally:
            conn.close()

    def log_message(self, format, *args):
        pass


ThreadingHTTPServer(('0.0.0.0', 8092), Handler).serve_forever()
