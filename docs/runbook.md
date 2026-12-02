# 운영 런북 — 배포 · 롤백 · 확장 · 모니터링 · 비용 · 정리

> 2026-12-01 기준 Azure에는 배포하지 않았다(실습키 활성화 실패, ADR-001 변경 기록). 이 문서는 Azure 구독을 확보한 뒤 적용할 절차다. 현재 공개 데모는 GitHub Pages이며, `main`에 push하면 GitHub Actions(`.github/workflows/ci.yml`)가 테스트 통과 후 재배포한다.

Azure에 배포한 서비스의 운영 명령을 순서대로 정리했다. 설정 값(리소스 그룹, 지역, 모델)은 `infra/azure.env`에 있으며, 예시는 `infra/azure.env.example`이다.

```bash
source infra/azure.env
APP=$(az containerapp list -g "$RG" --query "[0].name" -o tsv)
ACR=$(az acr list -g "$RG" --query "[0].name" -o tsv)
```

## 1. 배포

```bash
az login                                   # 담당자가 직접 수행(브라우저 로그인)
bash scripts/deploy_azure.sh --what-if-only  # 생성·변경될 리소스 사전 확인
bash scripts/deploy_azure.sh                 # 기반 리소스 → ACR 원격 빌드(web:<커밋>) → 앱
python proof/run_proof.py --tag <모델 태그> --url https://<앱 주소>   # AC 판정(AC-11 상태 확인 포함)
```

- 이미지 태그는 git 커밋 해시다. 태그로 실행 중인 코드 버전을 바로 확인할 수 있다.
- 로컬 Docker는 필요하지 않다. 빌드는 ACR이 수행한다(`az acr build`).

## 2. 롤백

리비전 모드가 Single이므로, 새 이미지로 교체하면 새 리비전이 전체 트래픽을 받는다. 문제 발생 시 이전 커밋의 이미지로 교체한다.

```bash
az acr repository show-tags -n "$ACR" --repository web -o table       # 보관된 이미지 태그
az containerapp revision list -n "$APP" -g "$RG" -o table               # 리비전 기록
az containerapp update -n "$APP" -g "$RG" --image "$ACR.azurecr.io/web:<이전 태그>"
curl -s -o /dev/null -w "%{http_code}\n" "https://$(az containerapp show -n "$APP" -g "$RG" --query properties.configuration.ingress.fqdn -o tsv)/_stcore/health"
```

롤백 후 상태 확인 결과가 200이면 완료한다. 실제 롤백 수행 기록은 `docs/ops_log.md`에 남긴다.

## 3. 확장

- 규칙: HTTP 동시 요청 20개당 복제본 1개, 최소 `MIN_REPLICAS`(기본 1)·최대 2개(`infra/main.bicep`의 `scale`).
- 심사 기간(12/17까지)에는 최소 1개를 유지해 첫 접속 지연을 방지한다. 이후에는 0으로 낮춰 비용을 절감한다.

```bash
az containerapp update -n "$APP" -g "$RG" --min-replicas 0 --max-replicas 2
az containerapp replica list -n "$APP" -g "$RG" -o table   # 현재 실행 중인 복제본
```

## 4. 모니터링

- 앱 로그: `az containerapp logs show -n "$APP" -g "$RG" --tail 50`
- 컨테이너 상태 확인: 이미지의 HEALTHCHECK와 Container Apps의 Liveness·Readiness 검사가 모두 `/_stcore/health`를 점검한다.
- Log Analytics(작업 영역 `log-nl2sql-*`)에서 재시작·오류 기록을 조회한다.

```kusto
ContainerAppSystemLogs_CL | where TimeGenerated > ago(1d) | project TimeGenerated, Reason_s, Log_s | order by TimeGenerated desc
```

## 5. 비용

| 항목 | 비용 상한 방식 |
|---|---|
| Azure OpenAI | 배포별 분당 토큰 한도(`chatCapacity`·`embedCapacity`, 기본 3만), 공개 데모는 세션당 질문 30개 |
| Container Apps | 0.5 vCPU·1GiB, 최대 복제본 2개 |
| ACR | Basic 등급 |
| 전체 | 리소스 그룹 월 예산(`BUDGET`, 기본 30) — 실제 비용 80%·예상 비용 100% 초과 시 구독 소유자에게 메일 발송 |

## 6. 정리(과제 종료 후)

```bash
az group delete -n "$RG" --yes --no-wait   # 리소스 그룹 전체 삭제(복구 불가)
```

Azure OpenAI 리소스는 삭제 후에도 48시간 동안 「일시 삭제」 상태로 유지되어 같은 이름을 사용할 수 없다. 영구 삭제하려면 `az cognitiveservices account purge`를 실행한다.
