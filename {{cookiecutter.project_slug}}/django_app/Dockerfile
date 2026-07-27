FROM public.ecr.aws/docker/library/python:3.12-slim

# Lambda Web Adapter: lets a normal WSGI app (gunicorn) run inside Lambda
# unmodified. Outside of an actual Lambda execution environment (e.g. when
# this same image is run locally with `docker run`), this extension is
# simply inert — Lambda's own bootstrap is what invokes it, and CMD below
# runs a plain gunicorn server either way.
COPY --from=public.ecr.aws/awsguru/aws-lambda-adapter:0.8.4 /lambda-adapter /opt/extensions/lambda-adapter

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV PORT=8080
EXPOSE 8080

CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8080", "--workers", "1", "--threads", "2"]
