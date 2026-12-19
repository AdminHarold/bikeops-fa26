import asyncio, logging, os, secrets
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, Field
from .service import Service, Conflict

log=logging.getLogger('uvicorn.error')
class Incoming(BaseModel):
    request_key: str=Field(min_length=8,max_length=80)
    ticket_id: int=Field(gt=0)
    observed_text: str=Field(min_length=1,max_length=4000)
class Decision(BaseModel):
    attachment_id: int=Field(gt=0)
    prediction_id: int=Field(gt=0)
    technician_id: int=Field(gt=0)
    label: str
    rationale: str=Field(min_length=1,max_length=1000)

def create_app(service, interval=5):
    token=secrets.token_urlsafe(32)
    @asynccontextmanager
    async def lifespan(app):
        await asyncio.to_thread(service.bootstrap)
        async def loop():
            while True:
                try: await asyncio.to_thread(service.retrain)
                except Exception: log.error('Scheduled training failed; existing transaction rolled back')
                await asyncio.sleep(interval)
        task=asyncio.create_task(loop()) if interval else None
        try: yield
        finally:
            if task:
                task.cancel()
                try: await task
                except asyncio.CancelledError: pass
    api=FastAPI(title='Bike-share maintenance review',lifespan=lifespan)
    api.add_middleware(TrustedHostMiddleware,allowed_hosts=['127.0.0.1','localhost','testserver'])
    def check(value):
        if not value or not secrets.compare_digest(value,token): raise HTTPException(403,'Invalid local session token')
    def call(fn,*args):
        try: return fn(*args)
        except Conflict as e: raise HTTPException(409,str(e)) from e
        except ValueError as e: raise HTTPException(400,str(e)) from e
    @api.get('/',response_class=HTMLResponse)
    def index(): return HTMLResponse((Path(__file__).parent/'index.html').read_text().replace('__SESSION_TOKEN__',token),headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})
    @api.get('/api/state')
    def state(): return service.snapshot()
    @api.post('/api/notes')
    def ingest(body:Incoming,x_session_token:str|None=Header(default=None)): check(x_session_token); return call(service.ingest,body.request_key,body.ticket_id,body.observed_text)
    @api.post('/api/reviews')
    def review(body:Decision,x_session_token:str|None=Header(default=None)): check(x_session_token); return call(service.review,body.attachment_id,body.prediction_id,body.technician_id,body.label,body.rationale)
    @api.post('/api/train')
    def train(x_session_token:str|None=Header(default=None)): check(x_session_token); return call(service.retrain)
    return api

def factory():
    url=os.environ['DATABASE_URL']
    if not url.startswith('postgresql+psycopg://'): raise RuntimeError('Production demonstration requires PostgreSQL; use test fixture explicitly for SQLite')
    return create_app(Service(url),interval=5)
