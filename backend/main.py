from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.routers import (
    alerts,
    analytics,
    auth,
    categories,
    forecast,
    imports,
    products,
    reports,
    sales,
)

app = FastAPI(title="Shop Insight API")

app.include_router(auth.router)
app.include_router(categories.router)
app.include_router(products.router)
app.include_router(sales.router)
app.include_router(alerts.router)
app.include_router(analytics.router)
app.include_router(forecast.router)
app.include_router(reports.router)
app.include_router(imports.router)



@app.get("/")
def home():
    return {"message": "Shop Insight Backend is running!"}


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.get("/health/db")
def health_db(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"database": "ok"}