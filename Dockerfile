FROM python:3.11-slim

# Dependencias del sistema para pyodbc (SQL Server) y compilación
RUN apt-get update && apt-get install -y \
    gcc g++ curl gnupg unixodbc-dev \
    && curl https://packages.microsoft.com/keys/microsoft.asc | apt-key add - \
    && curl https://packages.microsoft.com/config/debian/11/prod.list \
       -o /etc/apt/sources.list.d/mssql-release.list \
    && apt-get update \
    && ACCEPT_EULA=Y apt-get install -y msodbcsql17 \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Render inyecta $PORT en tiempo de ejecución
CMD uvicorn main:app --host 0.0.0.0 --port ${PORT:-8080}
