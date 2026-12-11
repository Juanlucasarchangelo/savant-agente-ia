"""Restricted ingress for the temporary WhatsApp tunnel.

Run on loopback only. Never point the public tunnel at the admin server.
The main application's webhook remains responsible for authentication,
installation lookup, event filtering and deduplication.
"""
import re
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

MAX_IN_FLIGHT = 16
MAX_BODY = 16 * 1024 * 1024
UPSTREAM = 'http://127.0.0.1:8000'
WEBHOOK_PATH = re.compile(
    r'/webhooks/whatsapp/[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-'
    r'[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}', re.ASCII
)


def create_app(transport=None):
    @asynccontextmanager
    async def lifespan(app):
        async with httpx.AsyncClient(
            base_url=UPSTREAM,
            timeout=httpx.Timeout(15.0, connect=3.0),
            follow_redirects=False,
            trust_env=False,
            transport=transport,
        ) as client:
            app.state.upstream = client
            app.state.active = 0
            yield

    gateway = FastAPI(
        docs_url=None, redoc_url=None, openapi_url=None,
        debug=False, lifespan=lifespan, redirect_slashes=False,
    )

    @gateway.post('/webhooks/whatsapp/{cid}')
    async def forward(cid: str, request: Request):
        path = request.url.path
        raw_path = request.scope.get('raw_path', b'')
        if (not WEBHOOK_PATH.fullmatch(path) or
                raw_path != path.encode('ascii') or request.url.query):
            return JSONResponse({'detail': 'Not found'}, status_code=404)
        tokens = request.headers.getlist('x-savant-webhook-token')
        if (len(tokens) != 1 or not tokens[0] or len(tokens[0]) > 256 or
                not re.fullmatch(r'[A-Za-z0-9_-]+', tokens[0])):
            return JSONResponse({'detail': 'Não autorizado.'}, status_code=401)
        if request.headers.get('content-encoding', 'identity').lower() != 'identity':
            return JSONResponse({'detail': 'Formato não suportado.'}, status_code=415)
        if request.app.state.active >= MAX_IN_FLIGHT:
            return JSONResponse({'detail': 'Serviço ocupado.'}, status_code=429)
        request.app.state.active += 1
        try:
            return await relay(request, path, tokens[0])
        finally:
            request.app.state.active -= 1

    async def relay(request, path, token):
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_BODY:
                return JSONResponse({'detail': 'Evento muito grande.'}, status_code=413)
            body.extend(chunk)
        try:
            response = await request.app.state.upstream.post(
                path,
                content=bytes(body),
                headers={'Content-Type': 'application/json',
                         'X-Savant-Webhook-Token': token},
            )
        except httpx.RequestError:
            # Do not retry: the main application might have accepted the event.
            return JSONResponse({'detail': 'Serviço indisponível.'}, status_code=503)
        if response.status_code == 202:
            return JSONResponse({'status': 'received'}, status_code=202)
        if response.status_code in (400, 401, 403, 404, 413, 415, 422, 429):
            return JSONResponse({'detail': 'Evento recusado.'}, status_code=response.status_code)
        return JSONResponse({'detail': 'Serviço indisponível.'}, status_code=502)

    return gateway


app = create_app()
