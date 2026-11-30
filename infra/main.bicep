// NL2SQL 메타데이터 코파일럿 — Azure 리소스 정의(리소스 그룹 범위)
// 배포: scripts/deploy_azure.sh (what-if → 1단계: 앱 없이 → 이미지 빌드 → 2단계: 앱 포함)
// 키 없는 구성: Azure OpenAI 는 로컬 인증(키)을 끄고, 앱은 사용자 할당 관리 ID 로 토큰을 받아 부른다.

@description('리소스 이름에 붙는 짧은 이름')
param name string = 'nl2sql'
param location string = resourceGroup().location
@description('Azure OpenAI 지역. 모델이 없는 지역이면 다른 곳으로 둔다')
param openAiLocation string = location
@description('비우면 컨테이너 앱을 만들지 않는다(1단계: 레지스트리를 먼저 만들고 이미지를 빌드하기 위해)')
param appImage string = ''
param chatModelName string
param chatModelVersion string
param chatSkuName string = 'GlobalStandard'
@description('분당 토큰 한도(단위 1000). 공개 데모의 비용 상한 역할도 한다')
param chatCapacity int = 30
param embedModelName string = 'text-embedding-3-small'
param embedModelVersion string = '1'
param embedSkuName string = 'GlobalStandard'
param embedCapacity int = 30
@description('az login 한 사람(평가를 노트북에서 돌릴 때 필요). 비우면 역할을 주지 않는다')
param principalId string = ''
param minReplicas int = 1
param maxReplicas int = 2
@description('월 예산(통화는 구독 청구 통화). 0 이면 만들지 않는다')
param monthlyBudget int = 30
param budgetStartDate string = utcNow('yyyy-MM-01')

var token = toLower(uniqueString(resourceGroup().id, name))
var tags = { project: 'nl2sql-metadata-copilot' }
var acrPullRole = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '7f951dda-4ed3-4680-a7ca-43fe172d538d')
var openAiUserRole = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd')

resource logs 'Microsoft.OperationalInsights/workspaces@2022-10-01' = {
  name: 'log-${name}-${token}'
  location: location
  tags: tags
  properties: { sku: { name: 'PerGB2018' }, retentionInDays: 30 }
}

resource env 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: 'cae-${name}-${token}'
  location: location
  tags: tags
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: { customerId: logs.properties.customerId, sharedKey: logs.listKeys().primarySharedKey }
    }
  }
}

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: 'cr${name}${token}'
  location: location
  tags: tags
  sku: { name: 'Basic' }
  properties: { adminUserEnabled: false }
}

resource uami 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-${name}-${token}'
  location: location
  tags: tags
}

resource acrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(acr.id, uami.id, acrPullRole)
  scope: acr
  properties: { roleDefinitionId: acrPullRole, principalId: uami.properties.principalId, principalType: 'ServicePrincipal' }
}

resource openai 'Microsoft.CognitiveServices/accounts@2024-10-01' = {
  name: 'oai-${name}-${token}'
  location: openAiLocation
  tags: tags
  kind: 'OpenAI'
  sku: { name: 'S0' }
  properties: {
    customSubDomainName: 'oai-${name}-${token}'
    publicNetworkAccess: 'Enabled'
    disableLocalAuth: true
  }
}

resource chat 'Microsoft.CognitiveServices/accounts/deployments@2024-10-01' = {
  parent: openai
  name: 'chat'
  sku: { name: chatSkuName, capacity: chatCapacity }
  properties: { model: { format: 'OpenAI', name: chatModelName, version: chatModelVersion } }
}

resource embedding 'Microsoft.CognitiveServices/accounts/deployments@2024-10-01' = {
  parent: openai
  name: 'embed'
  dependsOn: [chat]
  sku: { name: embedSkuName, capacity: embedCapacity }
  properties: { model: { format: 'OpenAI', name: embedModelName, version: embedModelVersion } }
}

resource appOpenAiUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(openai.id, uami.id, openAiUserRole)
  scope: openai
  properties: { roleDefinitionId: openAiUserRole, principalId: uami.properties.principalId, principalType: 'ServicePrincipal' }
}

resource devOpenAiUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(principalId)) {
  name: guid(openai.id, principalId, openAiUserRole)
  scope: openai
  properties: { roleDefinitionId: openAiUserRole, principalId: principalId, principalType: 'User' }
}

resource app 'Microsoft.App/containerApps@2024-03-01' = if (!empty(appImage)) {
  name: 'ca-${name}-${token}'
  location: location
  tags: tags
  dependsOn: [acrPull, appOpenAiUser]
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${uami.id}': {} } }
  properties: {
    managedEnvironmentId: env.id
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 8501
        transport: 'auto'
        allowInsecure: false
        stickySessions: { affinity: 'sticky' }
      }
      registries: [{ server: acr.properties.loginServer, identity: uami.id }]
    }
    template: {
      containers: [
        {
          name: 'web'
          image: appImage
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: [
            { name: 'COPILOT_LLM', value: 'azure' }
            { name: 'AZURE_OPENAI_ENDPOINT', value: openai.properties.endpoint }
            { name: 'AZURE_OPENAI_CHAT_DEPLOYMENT', value: chat.name }
            { name: 'AZURE_OPENAI_EMBED_DEPLOYMENT', value: embedding.name }
            { name: 'AZURE_CLIENT_ID', value: uami.properties.clientId }
          ]
          probes: [
            { type: 'Liveness', httpGet: { path: '/_stcore/health', port: 8501 }, initialDelaySeconds: 10, periodSeconds: 30 }
            { type: 'Readiness', httpGet: { path: '/_stcore/health', port: 8501 }, initialDelaySeconds: 5, periodSeconds: 10 }
          ]
        }
      ]
      scale: {
        minReplicas: minReplicas
        maxReplicas: maxReplicas
        rules: [{ name: 'http', http: { metadata: { concurrentRequests: '20' } } }]
      }
    }
  }
}

resource budget 'Microsoft.Consumption/budgets@2023-05-01' = if (monthlyBudget > 0) {
  name: 'budget-${name}'
  properties: {
    category: 'Cost'
    amount: monthlyBudget
    timeGrain: 'Monthly'
    timePeriod: { startDate: budgetStartDate }
    notifications: {
      actual80: { enabled: true, operator: 'GreaterThan', threshold: 80, contactEmails: [], contactRoles: ['Owner'], thresholdType: 'Actual' }
      forecast100: { enabled: true, operator: 'GreaterThan', threshold: 100, contactEmails: [], contactRoles: ['Owner'], thresholdType: 'Forecasted' }
    }
  }
}

output acrName string = acr.name
output acrLoginServer string = acr.properties.loginServer
output openAiEndpoint string = openai.properties.endpoint
output chatDeployment string = chat.name
output embedDeployment string = embedding.name
output appUrl string = empty(appImage) ? '' : 'https://${app!.properties.configuration.ingress.fqdn}'
output appName string = empty(appImage) ? '' : app!.name
