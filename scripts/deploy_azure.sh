#!/usr/bin/env bash
# Azure 배포: what-if 로 만들 리소스를 먼저 보고 → 1단계(레지스트리·OpenAI·로그 등, 앱 없이) → 이미지 빌드(ACR, 로컬 Docker 불필요) → 2단계(앱).
# 전제: az login 완료, 구독 선택 완료. 설정은 infra/azure.env (예: infra/azure.env.example).
# 사용: bash scripts/deploy_azure.sh [--what-if-only]
set -euo pipefail
cd "$(dirname "$0")/.."
source infra/azure.env
: "${RG:?}" "${LOCATION:?}" "${CHAT_MODEL:?}" "${CHAT_VERSION:?}"
OPENAI_LOCATION="${OPENAI_LOCATION:-$LOCATION}"
TAG="${TAG:-$(git rev-parse --short HEAD)}"
ME="$(az ad signed-in-user show --query id -o tsv 2>/dev/null || true)"

for ns in Microsoft.App Microsoft.ContainerRegistry Microsoft.CognitiveServices Microsoft.OperationalInsights Microsoft.ManagedIdentity; do
  az provider register -n "$ns" --wait >/dev/null
done
az group create -n "$RG" -l "$LOCATION" --tags project=nl2sql-metadata-copilot -o none

PARAMS=(location="$LOCATION" openAiLocation="$OPENAI_LOCATION" chatModelName="$CHAT_MODEL" chatModelVersion="$CHAT_VERSION"
        chatSkuName="${CHAT_SKU:-GlobalStandard}" embedModelName="${EMBED_MODEL:-text-embedding-3-small}"
        embedModelVersion="${EMBED_VERSION:-1}" embedSkuName="${EMBED_SKU:-GlobalStandard}"
        principalId="$ME" minReplicas="${MIN_REPLICAS:-1}" monthlyBudget="${BUDGET:-30}")

echo "== what-if (만들거나 바꿀 리소스 미리 보기)"
az deployment group what-if -g "$RG" -f infra/main.bicep -p "${PARAMS[@]}" appImage="${PREV_IMAGE:-}" --no-pretty-print -o json \
  | python3 -c "import json,sys; d=json.load(sys.stdin); [print(' ', c['changeType'], c['resourceId'].split('/providers/')[-1]) for c in d.get('changes', [])]"
[ "${1:-}" = "--what-if-only" ] && exit 0

echo "== 1단계: 기반 리소스"
OUT=$(az deployment group create -g "$RG" -n base -f infra/main.bicep -p "${PARAMS[@]}" appImage="" --query properties.outputs -o json)
ACR=$(echo "$OUT" | python3 -c "import json,sys; print(json.load(sys.stdin)['acrName']['value'])")
LOGIN=$(echo "$OUT" | python3 -c "import json,sys; print(json.load(sys.stdin)['acrLoginServer']['value'])")

echo "== 이미지 빌드(ACR 원격 빌드): $LOGIN/web:$TAG"
az acr build -r "$ACR" -t "web:$TAG" -t web:latest . -o none

echo "== 2단계: 앱"
OUT=$(az deployment group create -g "$RG" -n app -f infra/main.bicep -p "${PARAMS[@]}" appImage="$LOGIN/web:$TAG" --query properties.outputs -o json)
echo "$OUT" | python3 -c "import json,sys; o=json.load(sys.stdin); print('앱 주소:', o['appUrl']['value']); print('OpenAI:', o['openAiEndpoint']['value'])"
