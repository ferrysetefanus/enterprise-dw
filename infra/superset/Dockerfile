FROM apache/superset:4.1.1

USER root

# PostgreSQL driver used by the NovaRetail DW connection.
RUN pip install --no-cache-dir "psycopg2-binary>=2.9.9"

COPY superset_config.py /app/pythonpath/superset_config.py
COPY init_superset.py /app/init_superset.py
COPY bootstrap.sh /app/bootstrap.sh
RUN chmod 0755 /app/bootstrap.sh

USER superset
WORKDIR /app

EXPOSE 8088
CMD ["/app/bootstrap.sh"]
