// NetRewind CI pipeline (US-02).
//
// Lints and tests every branch and pull request inside a python:3.8 container
// (the same Python as the DEVASC VM), then posts the result to the
// "NetRewind - Change Incidents" Webex room.
//
// CI only ever uses the mock device.  No router credentials are configured here,
// and none must be added: the DevNet sandbox is for people, not for Jenkins.
//
// Setup, credentials and troubleshooting: docs/JENKINS_SETUP.md
pipeline {
    agent {
        docker {
            image 'python:3.8'
        }
    }

    options {
        buildDiscarder(logRotator(numToKeepStr: '20'))
        disableConcurrentBuilds()
        timeout(time: 15, unit: 'MINUTES')
    }

    environment {
        // Jenkins "Secret text" credentials; the IDs must match docs/JENKINS_SETUP.md.
        // The build stops at these two lines until the credentials exist
        // (placeholder values are enough for a first build).
        WEBEX_BOT_TOKEN = credentials('netrewind-webex-token')
        WEBEX_ROOM_ID   = credentials('netrewind-webex-room-id')
        PIP_DISABLE_PIP_VERSION_CHECK = '1'
    }

    stages {
        stage('Install') {
            // A virtualenv in the workspace and --no-cache-dir: the container runs as the
            // Jenkins user, which has no writable home directory for pip's cache.
            steps {
                sh '''
                    python -m venv .venv
                    .venv/bin/python -m pip install --no-cache-dir -r requirements-dev.txt
                    .venv/bin/python -m pip install --no-cache-dir -e .
                '''
            }
        }

        stage('Lint') {
            steps {
                sh '.venv/bin/python -m flake8 netrewind tests scripts'
            }
        }

        stage('Test') {
            steps {
                sh '''
                    mkdir -p reports
                    .venv/bin/python -m pytest \
                        --junitxml=reports/junit.xml \
                        --cov=netrewind \
                        --cov-report=term-missing \
                        --cov-report=xml:reports/coverage.xml
                '''
            }
        }
    }

    post {
        always {
            junit allowEmptyResults: true, testResults: 'reports/junit.xml'
            archiveArtifacts artifacts: 'reports/**', allowEmptyArchive: true
        }
        // ci_notify.py uses only the standard library and never fails the build.
        success {
            sh 'python scripts/ci_notify.py SUCCESS'
        }
        unstable {
            sh 'python scripts/ci_notify.py UNSTABLE'
        }
        failure {
            sh 'python scripts/ci_notify.py FAILURE'
        }
        aborted {
            sh 'python scripts/ci_notify.py ABORTED'
        }
    }
}
