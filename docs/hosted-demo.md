# Hosted demo app

A public copy of the app that people can play with: two simulated shops with two weeks of history,
and a menu to switch between colleague, reviewer and administrator. It is separate from the static
page in `demo/`, which only plays back a recording.

Anyone with the link can change anything, so never put real data in it. The app and its Postgres
run in one Cloud Run container. The history is simulated when the image is built, and at startup
its dates are moved so it ends yesterday. Everything visitors do is lost when the container stops,
which happens after a while without visitors. There is no Redis or worker, so it doesn't learn
overnight.

## Try it locally

```bash
docker build --target demo -t clearwise-demo .
docker run -p 8000:8000 clearwise-demo
```

## Set up once

Install the [gcloud CLI](https://cloud.google.com/sdk/docs/install) and enable billing on the
project (`clearwise-514918`), then:

```bash
gcloud auth login
gcloud services enable run.googleapis.com artifactregistry.googleapis.com --project clearwise-514918
gcloud artifacts repositories create clearwise --repository-format docker \
  --location europe-west1 --project clearwise-514918
gcloud auth configure-docker europe-west1-docker.pkg.dev
```

## Deploy and reset

```bash
make demo-deploy   # build, push and deploy; prints the URL
make demo-reset    # start a fresh container with the original data
```

The service has at most one instance, because each instance has a database of its own. That also
caps the cost.
