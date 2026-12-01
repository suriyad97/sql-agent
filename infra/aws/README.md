# Deploying the SQL agent on AWS

The agent's AWS entrypoint is `app/agentcore_main.py`. It wraps the unchanged
LangGraph graph with `BedrockAgentCoreApp`, which serves `POST /invocations`
and `GET /ping` on port 8080: the contract AgentCore Runtime expects.

## 1. Test the entrypoint locally

```powershell
uv sync --extra aws
uv run python -m app.agentcore_main
```

In a second terminal:

```powershell
curl -X POST http://127.0.0.1:8080/invocations -H "Content-Type: application/json" -d "{\"prompt\": \"Top 5 product categories by revenue in 2025?\"}"
```

## 2. Prepare for the cloud

- **Database:** set `DATABASE_URL` to a real database (e.g. Amazon RDS) and
  connect as a read-only user. The sample SQLite file is only for demos.
- **Model:** either keep `ANTHROPIC_API_KEY`, or use Claude through Amazon
  Bedrock (IAM handles auth, no key to store): set
  `MODEL=bedrock_converse:<Bedrock model ID>`. `langchain-aws` is already in the `aws` extra.
- **Secrets:** don't ship `.env`. Use AgentCore Identity or AWS Secrets Manager
  for API keys and database passwords.
- **Network:** if the database sits in a private VPC, make sure the runtime can
  reach it, or run on ECS Fargate inside that VPC.
- **Memory:** calls that share an AgentCore session id share conversation
  memory (in-memory checkpointer, per session). For memory that outlives a
  session, swap `memory.py` to AgentCore Memory or a Postgres checkpointer.

## 3a. Deploy with the AgentCore CLI (recommended)

Prerequisites: Node.js 20+, Python 3.11+, `uv`, the AWS CDK, and AWS
credentials with AgentCore permissions.

```powershell
npm install -g @aws/agentcore
agentcore create          # choose a code-based Python template in the wizard
cd <project>
agentcore add runtime --name sql_agent --language python --protocol HTTP
```

`add runtime` creates `app/sql_agent/` with a README and an AGENTS.md. It
doesn't generate code. Copy this repo's `src/`, `app/agentcore_main.py` (as
the runtime's `main.py`) and dependencies into that folder as the generated
README describes. Then:

```powershell
agentcore dev             # test locally
agentcore deploy          # first deploy bootstraps CDK and takes a few minutes
agentcore invoke --runtime sql_agent --payload "{\"prompt\": \"Orders per month in 2025\"}"
agentcore status
agentcore logs
```

Adding a `Dockerfile` to the runtime folder switches it to a container
build. The one in `infra/Dockerfile` already meets the contract.

> The AgentCore CLI is new and changes fast. Check `agentcore --help` and the
> generated README if a flag differs.

## 3b. Deploy as a container yourself (ECS Fargate or AgentCore container runtime)

```powershell
docker buildx build --platform linux/arm64 -f infra/Dockerfile -t sql-agent:arm64 --load .
docker run --platform linux/arm64 -p 8080:8080 --env-file .env sql-agent:arm64
```

Push the image to Amazon ECR, then point an AgentCore container runtime or an
ECS Fargate service (ARM64/Graviton task) at it.

## References

- AgentCore CLI quickstart: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-get-started-cli.html
- Runtime HTTP contract (port 8080, ARM64): https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-http-protocol-contract.html
- Using any framework: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/using-any-agent-framework.html
