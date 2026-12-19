// Fake OpenAI-compatible server for end-to-end tests.
// - POST /v1/chat/completions: records the request body, answers with the next queued reply
//   (or "OK" when the queue is empty). Supports stream: true (SSE).
// - GET  /v1/models
// - POST /__queue   body: JSON array of reply strings (appended to the queue)
// - POST /__reset   clears queue and recorded requests
// - GET  /__requests  recorded request bodies, oldest first
import http from 'node:http';

const port = Number(process.argv[2] || 5555);
let queue = [];
let requests = [];

function readBody(req) {
    return new Promise((resolve) => {
        let b = '';
        req.on('data', (c) => { b += c; });
        req.on('end', () => resolve(b));
    });
}

function json(res, code, obj) {
    res.writeHead(code, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify(obj));
}

http.createServer(async (req, res) => {
    const url = req.url.replace(/\?.*$/, '');
    if (req.method === 'GET' && url.endsWith('/models')) {
        return json(res, 200, { object: 'list', data: [{ id: 'fake', object: 'model', owned_by: 'test' }] });
    }
    if (url === '/__queue') {
        const add = JSON.parse((await readBody(req)) || '[]');
        queue.push(...add);
        return json(res, 200, { queued: queue.length });
    }
    if (url === '/__reset') { queue = []; requests = []; return json(res, 200, { ok: true }); }
    if (url === '/__requests') return json(res, 200, requests);
    if (req.method === 'POST' && url.endsWith('/chat/completions')) {
        const body = JSON.parse((await readBody(req)) || '{}');
        requests.push(body);
        const text = queue.length ? queue.shift() : 'OK';
        if (text === '__HTTP500__') return json(res, 500, { error: { message: 'simulated failure' } });
        if (body.stream) {
            res.writeHead(200, { 'Content-Type': 'text/event-stream' });
            res.write(`data: ${JSON.stringify({ choices: [{ index: 0, delta: { content: text } }] })}\n\n`);
            res.write('data: [DONE]\n\n');
            return res.end();
        }
        return json(res, 200, {
            id: 'x', object: 'chat.completion', created: 0, model: 'fake',
            choices: [{ index: 0, message: { role: 'assistant', content: text }, finish_reason: 'stop' }],
            usage: { prompt_tokens: 1, completion_tokens: 1, total_tokens: 2 },
        });
    }
    json(res, 404, { error: 'not found' });
}).listen(port, '127.0.0.1', () => console.log('fake llm on', port));
