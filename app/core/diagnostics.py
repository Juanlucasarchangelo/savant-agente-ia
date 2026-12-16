"""Safe actionable diagnostics, without URLs, credentials or upstream bodies."""
import ssl
import socket
import httpx

def http_status(service, code):
    reason = {400:'requisição inválida; confira os parâmetros',401:'autenticação rejeitada; confira a credencial',403:'acesso negado; confira credencial e permissões',404:'rota não encontrada; confira URL e endpoint',409:'conflito de configuração ou estado',422:'dados recusados; confira os parâmetros',429:'limite de requisições ou saldo atingido',502:'gateway indisponível; confira túnel e servidor de origem',503:'serviço indisponível',504:'gateway excedeu o tempo limite',530:'falha no túnel Cloudflare; confira se está ativo'}.get(code, 'resposta inesperada do serviço')
    return f'{service}: HTTP {code} — {reason}.'

def transport_error(service, exc):
    if isinstance(exc, httpx.HTTPStatusError):
        return http_status(service, exc.response.status_code)
    if isinstance(exc, httpx.TimeoutException):
        return f'{service}: tempo limite excedido; confira conexão e disponibilidade.'
    cause=exc
    for _ in range(8):
        if isinstance(cause, ssl.SSLError): return f'{service}: falha TLS; confira certificado e endereço HTTPS.'
        if isinstance(cause, socket.gaierror): return f'{service}: DNS não resolveu o endereço; confira a URL e o túnel Cloudflare.'
        cause=getattr(cause,'__cause__',None) or getattr(cause,'__context__',None)
        if cause is None: break
    if isinstance(exc, httpx.ConnectError):
        return f'{service}: conexão não estabelecida; confira URL, DNS, túnel Cloudflare e servidor de origem.'
    if isinstance(exc, httpx.HTTPError):
        return f'{service}: falha de comunicação ({type(exc).__name__}); confira rede e disponibilidade.'
    return f'{service}: resposta inválida ou inesperada.'
