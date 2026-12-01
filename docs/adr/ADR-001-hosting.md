# ADR-001 배포 위치: Azure Container Apps

- 상태: 보류 (2026-12-01). 처음 결정은 2026-11-30

## 변경 기록 (2026-12-01)

과정에서 받은 Azure in Open 실습키가 활성화되지 않아 Azure 구독을 만들지 못했다. 키 유효성 검사는 통과하지만 [활성화]에서 「Azure 무료 계정을 사용할 자격이 없음」으로 막히고, 새 Microsoft 계정으로도 같다. Microsoft 지원 요청과 운영자 문의로 푸는 중이다.

그래서 지금 제출본은 아래처럼 낸다.

- 공개 데모: GitHub Pages 정적 데모(실제로 돌린 질의·승인·평가 기록). 아래 「기각한 대안」 첫 줄의 한계(심사자가 질문을 직접 넣어 볼 수 없음)는 그대로 남는다.
- 실시간 질의: 로컬 실행(`streamlit run app/app.py`, 로컬 Ollama).
- Azure 배포 준비물: `Dockerfile`, `infra/main.bicep`, `scripts/deploy_azure.sh`, `docs/runbook.md`. 구독이 생기면 이 문서의 결정대로 배포하고 상태를 「결정」으로 되돌린다.

## 결정

서비스(Streamlit 화면 + 질의 고리 + SQLite DW)를 컨테이너 이미지 하나로 만들어 **Azure Container Apps**에 올린다. 이미지는 Azure Container Registry(ACR)가 원격으로 빌드하고, 앱은 사용자 할당 관리 ID로 ACR과 Azure OpenAI에 접근한다. 인프라는 `infra/main.bicep` 한 파일로 정의하고 `scripts/deploy_azure.sh`가 what-if → 기반 리소스 → 이미지 빌드 → 앱 순서로 배포한다. GitHub Pages의 정적 데모(미리 돌린 기록)는 그대로 두어, Azure 앱이 멈춰도 평가 결과는 볼 수 있게 한다.

## 근거

- **상태가 없다.** DW는 읽기 전용 SQLite 파일(16MB)이라 이미지 안에 넣으면 된다. 데이터베이스 서버를 따로 둘 필요가 없다.
- **GPU가 필요 없다.** 모델은 Azure OpenAI가 맡는다(ADR-002). 컨테이너는 CPU 0.5개·메모리 1GiB면 된다.
- **트래픽이 적고 들쭉날쭉하다.** 심사 기간에만 사람이 들어온다. Container Apps는 요청 수로 복제본을 늘리고(HTTP 규칙, 최대 2개), 필요하면 0개까지 줄일 수 있다.
- **운영 부담이 작다.** 리비전(배포 판)마다 이미지가 남아 이전 판으로 되돌리기 쉽고, 로그가 Log Analytics로 모인다.
- **Streamlit은 웹소켓을 쓴다.** Container Apps 수신(ingress)은 웹소켓을 지원하고, 복제본이 둘이 돼도 같은 사용자를 같은 복제본으로 보내는 고정 세션(sticky session)을 켤 수 있다.

## 기각한 대안

| 대안 | 기각 이유 |
|---|---|
| GitHub Pages만 | 미리 돌린 기록만 보여 줄 수 있다. 심사자가 질문을 직접 넣어 볼 수 없다 |
| App Service(컨테이너) | 이 규모에서는 Container Apps와 할 수 있는 일이 비슷하다. 다만 요금제 단위로 늘 켜 두는 비용이 들고, 0개까지 줄이는 확장이 없다 |
| AKS(Azure Kubernetes Service) | 컨테이너 하나에 클러스터를 운영하는 것은 과하다. 노드 비용이 늘 든다 |
| VM에 Ollama + 로컬 모델 | 7B 모델을 CPU로 돌리면 답 하나에 30~60초가 걸리고, GPU VM은 비용이 크다 |

## 결과

- 배포 주소는 README와 결과보고 PPT에 적는다. 되돌리기·확장·비용 관리 절차는 `docs/runbook.md`에 있다.
- 공개 주소라 누구나 모델을 부를 수 있다. 그래서 세션당 질문 수 제한(AC-12), Azure OpenAI 배포의 분당 토큰 한도, 월 예산 알림으로 비용 상한을 둔다.
- 화면 안의 승인 기능은 공개 데모에서 끈다. 컨테이너 파일은 재시작하면 사라지고, 모르는 사람이 승인 메타데이터를 바꿀 수 있기 때문이다. 승인은 로컬 실행에서 한다.
