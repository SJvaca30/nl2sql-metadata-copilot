# 운영 런북 — 배포 · 되돌리기 · 확장 · 감시 · 비용 · 정리

> 2026-12-01 기준 Azure에는 배포하지 않았다(실습키 활성화 실패, ADR-001 변경 기록). 이 문서는 구독이 생겼을 때 쓸 Azure 절차다. 지금 공개 데모는 GitHub Pages이며, `main`에 push하면 GitHub Actions(`.github/workflows/ci.yml`)가 테스트를 통과한 뒤 다시 배포한다.

Azure에 올린 서비스를 운영할 때 쓰는 명령을 순서대로 적었다. 설정 값(리소스 그룹, 지역, 모델)은 `infra/azure.env`에 있다. 예시는 `infra/azure.env.example`이다.

```bash
source infra/azure.env
APP=$(az containerapp list -g "$RG" --query "[0].name" -o tsv)
ACR=$(az acr list -g "$RG" --query "[0].name" -o tsv)
```

## 1. 배포

```bash
az login                                   # 사람이 직접(브라우저 로그인)
bash scripts/deploy_azure.sh --what-if-only  # 만들거나 바꿀 리소스만 미리 본다
bash scripts/deploy_azure.sh                 # 기반 리소스 → ACR 원격 빌드(web:<커밋>) → 앱
python proof/run_proof.py --tag <모델 태그> --url https://<앱 주소>   # AC 판정(AC-11 상태 확인 포함)
```

- 이미지 태그는 git 커밋 해시다. 어떤 코드가 돌고 있는지 태그로 바로 안다.
- 로컬 Docker는 필요 없다. 빌드는 ACR이 한다(`az acr build`).

## 2. 되돌리기(롤백)

리비전 모드가 Single이라, 새 이미지로 바꾸면 새 리비전이 트래픽을 모두 받는다. 문제가 생기면 이전 커밋의 이미지로 다시 바꾼다.

```bash
az acr repository show-tags -n "$ACR" --repository web -o table       # 남아 있는 이미지 태그
az containerapp revision list -n "$APP" -g "$RG" -o table               # 리비전 기록
az containerapp update -n "$APP" -g "$RG" --image "$ACR.azurecr.io/web:<이전 태그>"
curl -s -o /dev/null -w "%{http_code}\n" "https://$(az containerapp show -n "$APP" -g "$RG" --query properties.configuration.ingress.fqdn -o tsv)/_stcore/health"
```

되돌린 뒤 상태 확인이 200이면 끝이다. 실제로 되돌려 본 기록은 `docs/ops_log.md`에 남긴다.

## 3. 확장

- 규칙: HTTP 동시 요청 20개마다 복제본 1개, 최소 `MIN_REPLICAS`(기본 1)·최대 2개(`infra/main.bicep`의 `scale`).
- 심사 기간(12/17까지)에는 최소 1개로 두어 첫 접속이 느리지 않게 한다. 그 뒤에는 0으로 낮춰 비용을 줄인다.

```bash
az containerapp update -n "$APP" -g "$RG" --min-replicas 0 --max-replicas 2
az containerapp replica list -n "$APP" -g "$RG" -o table   # 지금 떠 있는 복제본
```

## 4. 감시

- 앱 로그: `az containerapp logs show -n "$APP" -g "$RG" --tail 50`
- 컨테이너 상태 확인: 이미지의 HEALTHCHECK와 Container Apps의 Liveness·Readiness 검사가 모두 `/_stcore/health`를 본다.
- Log Analytics(작업 영역 `log-nl2sql-*`)에서 재시작·오류를 찾는다.

```kusto
ContainerAppSystemLogs_CL | where TimeGenerated > ago(1d) | project TimeGenerated, Reason_s, Log_s | order by TimeGenerated desc
```

## 5. 비용

| 항목 | 상한을 두는 방법 |
|---|---|
| Azure OpenAI | 배포마다 분당 토큰 한도(`chatCapacity`·`embedCapacity`, 기본 3만), 공개 데모는 세션당 질문 30개 |
| Container Apps | 0.5 vCPU·1GiB, 최대 복제본 2개 |
| ACR | Basic 등급 |
| 전체 | 리소스 그룹 월 예산(`BUDGET`, 기본 30) — 실제 80%·예상 100%를 넘으면 구독 소유자에게 메일 |

## 6. 정리(과제가 끝난 뒤)

```bash
az group delete -n "$RG" --yes --no-wait   # 리소스 그룹째 지운다. 되돌릴 수 없다
```

Azure OpenAI 리소스는 지운 뒤에도 48시간 동안 「일시 삭제」 상태로 남아 같은 이름을 못 쓴다. 완전히 지우려면 `az cognitiveservices account purge`를 쓴다.
