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

* The DEVASC VM is running and `docker --version` works inside it.  The VM image ships
  Docker 19.03.8, which is **too old** for Jenkins: do the upgrade below first.
* The VM can reach Docker Hub, GitHub and `webexapis.com`.
* Ken's bot token and the room ID of *NetRewind - Change Incidents* arrive in a **private**
  Webex message, never in a commit.  You do not need them for the first build: placeholders
  work (section 4).

### Upgrade Docker on the VM

With Docker 19.03.8, containers built on current Debian images do not start.  Jenkins and
`python:3.8` fail with `pthread_create failed (EPERM)`, `can't start new thread` or
`error adding seccomp filter rule for syscall clone3`.  Upgrading only `docker.io` is not
enough, because the old `runc` stays behind and then fails with the `clone3` message.
Upgrade all three packages:

```bash
sudo apt-get update
sudo apt-get install --only-upgrade docker.io runc containerd
sudo systemctl restart docker
docker --version
```

Then check that containers can start threads:

```bash
docker run --rm python:3.8 python -c "import threading; t=threading.Thread(target=lambda: print('threads ok')); t.start(); t.join()"
docker run --rm jenkins/jenkins:lts-jdk17 java -version
```

You should see `threads ok` and a Java version.  On our VM the Ubuntu 20.04 updates offered
`docker.io` 26.1.3, `runc` 1.1.12 and `containerd` 1.7.24, and both commands passed after
installing them.  If `docker ps` says permission denied, run
`sudo usermod -aG docker $USER` and log out and in again.

## 2. Start Jenkins in Docker

The stock Jenkins image has no Docker client, and the pipeline starts a `python:3.8`
container for every build.  Build a small image that adds the client, and give Jenkins access
to the VM's Docker socket.

Create a file called `Dockerfile` in an empty folder:

```dockerfile
FROM jenkins/jenkins:lts-jdk17
USER root
RUN apt-get update \
    && (apt-get install -y --no-install-recommends docker-cli \
        || apt-get install -y --no-install-recommends docker.io) \
    && rm -rf /var/lib/apt/lists/* \
    && docker --version
USER jenkins
```

The Docker client comes from the `docker-cli` package on the current Jenkins image.
Installing only `docker.io` with `--no-install-recommends` left the image without a `docker`
command.  The last line prints the client version, so the build fails if the client is
missing; look for a `Docker version ...` line near the end of the build output.

Then:

```bash
docker build -t netrewind-jenkins .

docker run -d --name jenkins --restart unless-stopped \
  -p 8080:8080 \
  -v jenkins_home:/var/jenkins_home \
  -v /var/run/docker.sock:/var/run/docker.sock \
  --group-add "$(stat -c '%g' /var/run/docker.sock)" \
  netrewind-jenkins

docker exec jenkins docker --version
docker exec jenkins docker ps
docker exec jenkins cat /var/jenkins_home/secrets/initialAdminPassword
```

`docker exec jenkins docker ps` must list the `jenkins` container: it proves that both the
client and the mounted socket work.  If the `cat` says the file does not exist, Jenkins is
still starting; wait a minute and repeat it.

Stop and start it later with `docker stop jenkins` and `docker start jenkins`.  The jobs and
credentials live in the `jenkins_home` volume, so they survive.  After a VM restart the
container should come back on its own (`--restart unless-stopped`); if it does not, run
`docker ps -a` and then `docker start jenkins`.  Shut the VM down from inside with
`sudo poweroff`, or with VirtualBox's *Send the shutdown signal*; the *Power Off* menu item
is like pulling the plug.

## 3. First login and plugins

Use a browser on your own computer, not the one inside the VM.  The VM's Chromium is too old
to draw Jenkins's buttons and checkboxes: pages show no **Add Credentials**, **Install** or
**Save**.  In VirtualBox select the VM, then **Settings -> Network -> Adapter 1 -> Advanced ->
Port Forwarding**, and add a rule: protocol TCP, host port `8080`, guest port `8080`.  This
also works while the VM is running.  If the adapter is not NAT, use
`http://<VM address>:8080` instead (`hostname -I` in the VM prints the address).

1. Open <http://localhost:8080> and paste the admin password.
2. Choose **Install suggested plugins**, then create your admin user.
3. **Manage Jenkins -> Plugins -> Available plugins**: install **Docker Pipeline** and, if it is
   not already installed, **GitHub Branch Source**, then restart Jenkins when it offers to.
   Use the search box on the *Plugins* page; the one on the Manage Jenkins page only searches
   settings and always says "No results".

If the *Install* checkbox is missing, install both plugins from the VM terminal instead:

```bash
docker exec jenkins jenkins-plugin-cli --plugin-download-directory /var/jenkins_home/plugins --plugins docker-workflow github-branch-source
docker restart jenkins
```

Manage Jenkins will show security warnings and a "Java 17 end of life" notice.  They do not
matter for a CI server on your own VM; do not update Jenkins or its plugins during the
project.

## 4. Add the two credentials

**Manage Jenkins -> Credentials -> System -> Global credentials -> Add Credentials**, once
for each row.  Kind is **Secret text**, Scope **Global** (the default), and the **ID must match
exactly**, because the `Jenkinsfile` refers to it.

| ID | Secret | Where it comes from |
|----|--------|---------------------|
| `netrewind-webex-token` | the bot token | Ken, private message |
| `netrewind-webex-room-id` | the room ID of *NetRewind - Change Incidents* | Ken, private message |

Until the bot exists you can enter any text as a placeholder.  The build still runs, and
`ci_notify.py` prints that Webex rejected the message instead of failing the build.

## 5. Create the job

### First, a GitHub token (required)

Jenkins reads the repository through the GitHub API.  Without a login GitHub allows only 60
requests an hour.  The first scan and the first builds use them up, and the builds then sit
at *Branch indexing* with `Jenkins-Imposed API Limiter ... Sleeping for N min` in the log.
Give Jenkins a token before the first scan:

1. On GitHub, signed in as yourself: **Settings -> Developer settings -> Personal access
   tokens -> Tokens (classic) -> Generate new token (classic)**.  Note `netrewind-jenkins`,
   expiration 30 days, and **no scopes ticked**: the repository is public, and the token only
   has to identify you.  Copy the token.
2. In Jenkins: **Manage Jenkins -> Credentials -> System -> Global credentials -> Add
   Credentials**.  Kind **Username with password**, Username = your GitHub username,
   Password = the token, ID `github-readonly`.

Paste the token only into that Jenkins form: never into the repository, a commit or a chat.
Delete it on GitHub when the project is over.

### Then the job

1. **New Item** -> name `net-rewind` -> **Multibranch Pipeline** -> OK.
2. **Branch Sources -> Add source -> GitHub**.  Credentials: `github-readonly`.  Repository
   HTTPS URL: `https://github.com/kencchio/net-rewind`.
3. **Build Configuration**: Mode *by Jenkinsfile*, Script Path `Jenkinsfile`.
4. **Scan Multibranch Pipeline Triggers**: tick *Periodically if not otherwise run*, interval
   *5 minutes*.
5. Save.  Jenkins scans the repository and creates one job per branch and pull request that
   contains a `Jenkinsfile`.

The token has no scopes, so Jenkins cannot write commit statuses to the repository and the
console shows `Could not update commit status`.  That line is harmless.

If builds started before the token was set and are stuck at *Branch indexing*, a new token
does not rescue them, because they keep their anonymous connection.  Abort them, run **Scan
Repository Now**, and click **Build Now** on each branch.  A build that was stopped this way
may show as failed; it is only history.

### Optional: webhook through ngrok

Not recommended for this project: it puts your Jenkins login page on the public internet, and
the 5-minute scan is enough for the demo.  If you still want it, here is how.

Instead of waiting up to 5 minutes, let GitHub tell Jenkins about each push.

1. On the VM: `ngrok http 8080` and copy the `https://...ngrok...` address.
2. GitHub -> repository **Settings -> Webhooks -> Add webhook**.  Payload URL:
   `https://<your ngrok address>/github-webhook/`, content type `application/json`, event
   *Just the push event* (add *Pull requests* if you want PR builds to start immediately).

The ngrok address changes every time ngrok restarts, so update the webhook when it does.

## 6. Check that it works

1. Open the job, choose **Scan Repository Now**, then open the `dev` branch job.  A scan does
   not rebuild a branch whose commit already has a build, so click **Build Now** on the
   branch to get a new one.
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

   **Pipeline Overview** in the build's left menu draws the stages as boxes, one green check
   each: a good screenshot for the report.  Click a stage to see its output.
3. The Webex room shows a message that begins **NetRewind CI: SUCCESS**.  While the Webex
   credentials are placeholders, the console instead ends with
   `ci_notify: Webex answered HTTP 401, message not delivered` and the build is still green.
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
| `docker: not found` or `script returned exit code 127` at the start of the build, followed by `Required context class hudson.Launcher is missing` | The pipeline could not start its container because the Jenkins image has no `docker` command.  Check with `docker exec jenkins docker --version`; if it fails, rebuild the image from the Dockerfile in section 2 and recreate the container (the data stays in the `jenkins_home` volume). |
| `permission denied ... /var/run/docker.sock` | The container was started without `--group-add`.  Recreate it with the command in section 2. |
| `Cannot connect to the Docker daemon` | Docker is not running in the VM, or the socket was not mounted. |
| `pthread_create failed (EPERM)`, `can't start new thread`, or `error adding seccomp filter rule for syscall clone3` | Docker, `runc` or `containerd` on the VM is too old.  See "Upgrade Docker on the VM" in section 1. |
| A build sits at *Branch indexing* with `Jenkins-Imposed API Limiter ... Sleeping` | Jenkins is reading GitHub without a login and hit the 60-requests-an-hour limit.  Add the token from section 5, abort the stuck builds, run **Scan Repository Now**, then **Build Now**. |
| The Jenkins pages show no buttons or checkboxes | The VM's Chromium is too old.  Open Jenkins from your own computer through the port forward in section 3. |
| Jenkins does not answer after the VM restarted | `docker ps -a`, then `docker start jenkins`.  The jobs, credentials and plugins are in the `jenkins_home` volume (`docker volume ls`). |
| `ci_notify: Webex answered HTTP 401` | Wrong or expired bot token.  Update the credential; the build result itself is unaffected. |
| `ci_notify: Webex answered HTTP 404` or `400` | Wrong room ID, or the bot has not been added to the room. |
| The scan finds no branches | Check the repository URL, and that the branch has a `Jenkinsfile` at its top level. |
| Nothing happens after a push | Without the webhook, wait for the 5-minute scan or run **Scan Repository Now**. |
| A scan finds the branch but does not start a build | The commit already has a build.  Click **Build Now** on the branch. |
