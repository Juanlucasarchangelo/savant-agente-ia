import asyncio
import httpx
from app.channels import webhook_gateway as g
from test_webhook_gateway import PATH, HEADERS

def test_concurrent_gateway_limit(monkeypatch):
    monkeypatch.setattr(g,'MAX_IN_FLIGHT',4)
    async def run():
        entered=0
        release=asyncio.Event()
        ready=asyncio.Event()
        async def upstream(req):
            nonlocal entered
            entered+=1
            if entered==4:ready.set()
            await release.wait()
            return httpx.Response(202)
        app=g.create_app(httpx.MockTransport(upstream))
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
                jobs=[asyncio.create_task(c.post(PATH,headers=HEADERS,json={})) for _ in range(4)]
                await asyncio.wait_for(ready.wait(),2)
                excess=await asyncio.gather(*[c.post(PATH,headers=HEADERS,json={}) for _ in range(20)])
                assert all(r.status_code==429 for r in excess)
                release.set()
                assert all(r.status_code==202 for r in await asyncio.gather(*jobs))
                assert app.state.active==0
                assert (await c.post(PATH,headers=HEADERS,json={})).status_code==202
    asyncio.run(run())
