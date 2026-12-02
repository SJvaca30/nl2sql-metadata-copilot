# ADR-001 배포 위치: Azure Container Apps

- 상태: 보류 (2026-12-01). 최초 결정은 2026-11-30

## 변경 기록 (2026-12-01)

과정에서 제공된 Azure in Open 실습키가 활성화되지 않아 Azure 구독을 생성하지 못했다. 키 유효성 검사는 통과하지만 [활성화] 단계에서 「Azure 무료 계정을 사용할 자격이 없음」 오류가 발생하며, 새 Microsoft 계정으로도 결과가 같다. Microsoft 지원 요청과 과정 운영자 문의로 해결을 시도하고 있다.

따라서 현재 제출본은 다음과 같이 구성한다.

- 공개 데모: GitHub Pages 정적 데모(실제 실행한 질의·승인·평가 기록). 아래 「기각한 대안」 첫 행의 한계(심사자가 질문을 직접 입력할 수 없음)는 유지된다.
- 실시간 질의: 로컬 실행(`streamlit run app/app.py`, 로컬 Ollama).
- Azure 배포 준비물: `Dockerfile`, `infra/main.bicep`, `scripts/deploy_azure.sh`, `docs/runbook.md`. 구독을 확보하면 이 문서의 결정대로 배포하고 상태를 「결정」으로 변경한다.

## 결정

서비스(Streamlit 화면, 질의 처리 프로세스, SQLite DW)를 단일 컨테이너 이미지로 구성해 **Azure Container Apps**에 배포한다. 이미지는 Azure Container Registry(ACR)가 원격으로 빌드하고, 앱은 사용자 할당 관리 ID로 ACR과 Azure OpenAI에 접근한다. 인프라는 `infra/main.bicep` 한 파일로 정의하고, `scripts/deploy_azure.sh`가 what-if → 기반 리소스 → 이미지 빌드 → 앱 순서로 배포한다. GitHub Pages의 정적 데모(사전 실행 기록)는 유지해, Azure 앱이 중단돼도 평가 결과를 확인할 수 있게 한다.

## 근거

- **무상태(stateless) 구성이다.** DW는 읽기 전용 SQLite 파일(16MB)이므로 이미지에 포함하면 된다. 별도 데이터베이스 서버가 필요하지 않다.
- **GPU가 필요하지 않다.** Azure 배포 시 모델 추론은 Azure OpenAI가 담당한다(ADR-002의 Azure 경로). 컨테이너는 CPU 0.5개·메모리 1GiB로 충분하다.
- **트래픽이 적고 변동이 크다.** 접속은 심사 기간에 집중된다. Container Apps는 요청 수에 따라 복제본을 늘리고(HTTP 규칙, 최대 2개), 필요 시 0개까지 줄일 수 있다.
- **운영 부담이 작다.** 리비전(배포 버전)마다 이미지가 보관되어 이전 버전으로 롤백하기 쉽고, 로그가 Log Analytics에 수집된다.
- **Streamlit은 웹소켓을 사용한다.** Container Apps 수신(ingress)은 웹소켓을 지원하며, 복제본이 2개가 되어도 동일 사용자를 동일 복제본으로 연결하는 고정 세션(sticky session)을 설정할 수 있다.

## 기각한 대안

| 대안 | 기각 사유 |
|---|---|
| GitHub Pages만 사용 | 사전 실행 기록만 제공할 수 있다. 심사자가 질문을 직접 입력할 수 없다 |
| App Service(컨테이너) | 이 규모에서는 Container Apps와 기능이 유사하다. 다만 요금제 단위로 상시 가동 비용이 발생하고, 0개까지 축소하는 확장 기능이 없다 |
| AKS(Azure Kubernetes Service) | 단일 컨테이너를 위해 클러스터를 운영하는 것은 과도하다. 노드 비용이 상시 발생한다 |
| VM에 Ollama + 로컬 모델 | 7B 모델을 CPU로 실행하면 응답 1건당 30~60초가 소요되고, GPU VM은 비용 부담이 크다 |

## 결과

- 배포 주소는 README와 결과보고 PPT에 기재한다. 롤백·확장·비용 관리 절차는 `docs/runbook.md`에 정리했다.
- 공개 주소이므로 누구나 모델을 호출할 수 있다. 이에 세션당 질문 수 제한(AC-12), Azure OpenAI 배포의 분당 토큰 한도, 월 예산 알림으로 비용 상한을 설정한다.
- 공개 데모에서는 화면의 승인 기능을 비활성화한다. 컨테이너 파일은 재시작 시 초기화되고, 외부 사용자가 승인 메타데이터를 변경할 수 있기 때문이다. 승인은 로컬 실행 환경에서 수행한다.
