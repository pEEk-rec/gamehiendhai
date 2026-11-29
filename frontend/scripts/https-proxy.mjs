// HTTPS front door for testing on a phone.
//
// Phones only allow the camera on https pages, but the Mac is easier to use on
// plain http://localhost:3000. So the dev server stays on http :3000, and this
// forwards https://<mac-ip>:3443 to it (page, API via next.config rewrites, and
// the dev server's live-reload websocket). Uses the self-signed certificate
// from `npm run phone-cert`; the phone shows a one-time warning to accept.
import fs from "node:fs";
import http from "node:http";
import https from "node:https";
import net from "node:net";

const TARGET_PORT = Number(process.env.TARGET_PORT || 3000);
const PORT = Number(process.env.HTTPS_PORT || 3443);
const tls = { key: fs.readFileSync("certificates/dev-key.pem"), cert: fs.readFileSync("certificates/dev-cert.pem") };

const server = https.createServer(tls, (req, res) => {
  const upstream = http.request(
    { host: "127.0.0.1", port: TARGET_PORT, method: req.method, path: req.url,
      headers: { ...req.headers, "x-forwarded-proto": "https", "x-forwarded-host": req.headers.host } },
    (r) => { res.writeHead(r.statusCode || 502, r.headers); r.pipe(res); },
  );
  upstream.on("error", () => { if (!res.headersSent) res.writeHead(502); res.end("Dev server on :" + TARGET_PORT + " is not running"); });
  req.pipe(upstream);
});

// Websockets (hot reload): pass the raw connection through.
server.on("upgrade", (req, socket, head) => {
  const up = net.connect(TARGET_PORT, "127.0.0.1", () => {
    up.write(`${req.method} ${req.url} HTTP/1.1\r\n` + Object.entries(req.headers).map(([k, v]) => `${k}: ${v}`).join("\r\n") + "\r\n\r\n");
    if (head?.length) up.write(head);
    socket.pipe(up).pipe(socket);
  });
  up.on("error", () => socket.destroy());
  socket.on("error", () => up.destroy());
});

server.listen(PORT, "0.0.0.0", () => console.log(`HTTPS for phones: https://<this Mac's Wi-Fi IP>:${PORT}  ->  http://localhost:${TARGET_PORT}`));
