FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1
COPY pingserver_v2/ pingserver_v2/
COPY web/ web/
COPY LICENSE NOTICE ./
USER 65532:65532
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=4s CMD ["python","-c","import http.client as h; c=h.HTTPConnection('127.0.0.1',8765,timeout=2); c.request('GET','/healthz'); assert c.getresponse().status==200"]
CMD ["python","-m","pingserver_v2.cli","serve","--bind","0.0.0.0"]