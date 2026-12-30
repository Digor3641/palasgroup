"""PyCharm'da bu dosyayı çalıştır (sağ tık > Run 'run')."""
import os

import uvicorn
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

if __name__ == "__main__":
    uvicorn.run("app.main:app", host="127.0.0.1", port=int(os.getenv("PORT", "8000") or 8000), reload=True)
