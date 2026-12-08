FROM apache/superset:4.1.1

USER root

# PostgreSQL driver required by the NovaRetail DW connection.
RUN pip install --no-cache-dir "psycopg2-binary==2.9.10"

COPY superset_config.py /app/pythonpath/superset_config.py
COPY bootstrap.sh /app/bootstrap.sh

RUN chmod +x /app/bootstrap.sh && chown -R superset:superset /app/pythonpath /app/bootstrap.sh

USER superset

ENV SUPERSET_CONFIG_PATH=/app/pythonpath/superset_config.py

CMD ["/app/bootstrap.sh"]
