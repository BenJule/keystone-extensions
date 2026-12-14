pipeline {
  agent { label 'domus-review-isolated' }
  options {
    disableConcurrentBuilds()
    disableRestartFromStage()
    skipDefaultCheckout(true)
    timeout(time: 15, unit: 'MINUTES')
    timestamps()
    buildDiscarder(logRotator(numToKeepStr: '15', artifactNumToKeepStr: '10'))
  }
  stages {
    stage('Host gate') {
      steps {
        sh '''
          set -eu
          test "$NODE_NAME" = domus-review-isolated
          test "$(hostname)" = Julias-PC
          test "$(id -un)" = domusci
          test "$(findmnt -n -o FSTYPE -T "$WORKSPACE")" = ext4
          export PATH="/home/domusci/forge-ci/toolchains/node/node-v24.24.0-linux-x64/bin:$PATH"
          test "$(node --version)" = v24.24.0
          test "$(npm --version)" = 11.21.3
          test "$(sha256sum "$(command -v node)" | cut -d' ' -f1)" = 33a44002e9325102d5c6b62ded489d780fa5de598991538bc3c83187718ce48f
          grep -qw avx2 /proc/cpuinfo
          command -v gitleaks
          command -v bwrap
        '''
      }
    }
    stage('Checkout reviewed candidate') {
      steps {
        deleteDir()
        checkout scm
        sh 'git rev-parse HEAD'
        sh 'gitleaks detect --no-git --redact --no-banner --source . --log-level error'
      }
    }
    stage('Admission hold') {
      steps {
        error('Review only: sandbox runner and dependency admission must be approved before execution')
      }
    }
  }
  post {
    cleanup { deleteDir() }
  }
}
