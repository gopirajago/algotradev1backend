from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import logging

from .database import engine, Base
from .routers import auth, profile, bots, market, signals, trades, pnl, news, dashboard
from .scheduler import start_scheduler, stop_scheduler

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting AlgoTrading Bot API...")
    Base.metadata.create_all(bind=engine)
    logger.info("Database tables created/verified")
    start_scheduler()
    yield
    stop_scheduler()
    logger.info("API shutting down")


app = FastAPI(
    title="AlgoTrading Bot - Indian Markets",
    description="AI-powered algorithmic trading bot for NSE/BSE/MCX with ChatGPT strategies and Gemini news",
    version="1.0.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(profile.router)
app.include_router(bots.router)
app.include_router(market.router)
app.include_router(signals.router)
app.include_router(trades.router)
app.include_router(pnl.router)
app.include_router(news.router)
app.include_router(dashboard.router)


@app.get("/")
def root():
    return {
        "message": "AlgoTrading Bot API - Indian Markets",
        "version": "1.0.0",
        "segments": ["CASH (NSE/BSE)", "F&O (NFO)", "MCX"],
        "docs": "/docs"
    }


@app.get("/health")
def health():
    return {"status": "healthy"}
