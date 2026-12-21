# Jenkins setup (CI server on the DEVASC VM)

Jenkins lints and tests every branch and pull request, then posts the result to the
**NetRewind - Change Incidents** Webex room.  Christian hosts the server; Miko owns the
pipeline code (`Jenkinsfile`, `scripts/ci_notify.py`).  Jenkins only needs to be running when
someone pushes or when you record the CI part of the video.

CI uses the **mock device only**.  Do not give Jenkins any `NETCONF_*` credentials.

```text
GitHub (kencchio/net-rewind) <-- scan every 5 min, or webhook --- Jenkins (Docker, DEVASC VM)
                                                                     |  runs each build in a python:3.8 container
                                                                     v
                                                       Webex room "NetRewind - Change Incidents"
```

## 1. Before you start

* The DEVASC VM is running and `docker --version` works inside it.
* The VM can reach Docker Hub, GitHub and `webexapis.com`.
* Ken has sent you (in a **private** Webex message, never in a commit) the bot token and the
  room ID of *NetRewind - Change Incidents*.

## 2. Start Jenkins in Docker

The stock Jenkins image has no Docker client, and the pipeline starts a `python:3.8`
container for every build.  Build a small image that adds the client, and give Jenkins access
to the VM's Docker socket.

Create a file called `Dockerfile` in an empty folder:

```dockerfile
FROM jenkins/jenkins:lts-jdk17
USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends docker.io \
    && rm -rf /var/lib/apt/lists/*
USER jenkins
```

Then:

```bash
docker build -t netrewind-jenkins .

docker run -d --name jenkins --restart unless-stopped \
  -p 8080:8080 \
  -v jenkins_home:/var/jenkins_home \
  -v /var/run/docker.sock:/var/run/docker.sock \
  --group-add "$(stat -c '%g' /var/run/docker.sock)" \
  netrewind-jenkins

docker exec jenkins cat /var/jenkins_home/secrets/initialAdminPassword
```

Stop and start it later with `docker stop jenkins` and `docker start jenkins`.  The jobs and
credentials live in the `jenkins_home` volume, so they survive.

## 3. First login and plugins

1. Open <http://localhost:8080> (or `http://<VM address>:8080`) and paste the admin password.
2. Choose **Install suggested plugins**, then create your admin user.
3. **Manage Jenkins -> Plugins -> Available plugins**: install **Docker Pipeline**, then restart
   Jenkins when it offers to.

## 4. Add the two credentials

**Manage Jenkins -> Credentials -> System -> Global credentials -> Add Credentials**, once
for each row.  Kind is **Secret text**, and the **ID must match exactly**, because the
`Jenkinsfile` refers to it.

| ID | Secret | Where it comes from |
|----|--------|---------------------|
| `netrewind-webex-token` | the bot token | Ken, private message |
| `netrewind-webex-room-id` | the room ID of *NetRewind - Change Incidents* | Ken, private message |

Until the bot exists you can enter any text as a placeholder.  The build still runs, and
`ci_notify.py` prints that Webex rejected the message instead of failing the build.

## 5. Create the job

1. **New Item** -> name `net-rewind` -> **Multibranch Pipeline** -> OK.
2. **Branch Sources -> Add source -> GitHub**.  Repository HTTPS URL:
   `https://github.com/kencchio/net-rewind`.  The repository is public, so no credentials are
   needed to read it.
3. **Build Configuration**: Mode *by Jenkinsfile*, Script Path `Jenkinsfile`.
4. **Scan Multibranch Pipeline Triggers**: tick *Periodically if not otherwise run*, interval
   *5 minutes*.
5. Save.  Jenkins scans the repository and creates one job per branch and pull request that
   contains a `Jenkinsfile`.

If the scan log says the GitHub API rate limit was hit, create a GitHub personal access token
with the `public_repo` scope, add it as a **Username with password** credential (your GitHub
username and the token), and select it under *Branch Sources -> Credentials*.

### Optional: webhook through ngrok

Instead of waiting up to 5 minutes, let GitHub tell Jenkins about each push.

1. On the VM: `ngrok http 8080` and copy the `https://...ngrok...` address.
2. GitHub -> repository **Settings -> Webhooks -> Add webhook**.  Payload URL:
   `https://<your ngrok address>/github-webhook/`, content type `application/json`, event
   *Just the push event* (add *Pull requests* if you want PR builds to start immediately).

The ngrok address changes every time ngrok restarts, so update the webhook when it does.

## 6. Check that it works

1. Open the job, choose **Scan Multibranch Pipeline Now**, then open the `dev` branch job.
2. A green build shows the stages **Install -> Lint -> Unit Tests -> Integration Tests ->
   Mock Smoke Run**.  The **Tests** tab lists every unit and integration test, and
   `reports/coverage.xml` is saved as a build artifact.

   | Stage | What it does | Fails the build when |
   |-------|--------------|----------------------|
   | Install | Creates `.venv` and installs the package with its dev requirements | A dependency cannot be installed |
   | Lint | `flake8 netrewind tests scripts` | Style or syntax errors |
   | Unit Tests | `pytest -m "not integration"` | Any unit test fails |
   | Integration Tests | `pytest -m integration`, coverage combined with the unit run | A test fails or coverage is below 85 % |
   | Mock Smoke Run | Runs `netrewind --mock apply` on the three demo files | The success demo does not exit 0, or a failure demo does not exit 2 (rolled back) |
3. The Webex room shows a message that begins **NetRewind CI: SUCCESS**.
4. For the report and the video, record a red build too: break one assertion on a throw-away
   branch, push it, watch the build fail and the Webex message say **FAILURE**, then revert.

You can preview the message without Jenkins or Webex:

```bash
BRANCH_NAME=dev BUILD_NUMBER=1 python scripts/ci_notify.py FAILURE --dry-run
```

## Troubleshooting

| Symptom | Cause and fix |
|---------|---------------|
| Build fails at `credentials('netrewind-webex-token')` | A credential is missing or its ID is misspelled.  See section 4; placeholders are fine. |
| `docker: not found` in the build log | Jenkins is running the stock image.  Rebuild it from the Dockerfile in section 2. |
| `permission denied ... /var/run/docker.sock` | The container was started without `--group-add`.  Recreate it with the command in section 2. |
| `Cannot connect to the Docker daemon` | Docker is not running in the VM, or the socket was not mounted. |
| `ci_notify: Webex answered HTTP 401` | Wrong or expired bot token.  Update the credential; the build result itself is unaffected. |
| `ci_notify: Webex answered HTTP 404` or `400` | Wrong room ID, or the bot has not been added to the room. |
| The scan finds no branches | Check the repository URL, and that the branch has a `Jenkinsfile` at its top level. |
| Nothing happens after a push | Without the webhook, wait for the 5-minute scan or run **Scan Multibranch Pipeline Now**. |
