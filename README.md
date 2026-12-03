# jhipster-mcp evals

Can an AI agent with [jhipster-mcp](https://github.com/jhipster/jhipster-mcp) build real JHipster apps from a plain-language request? Each eval here is one use case: an app from a published tutorial, described the way a developer would ask for it. The runner gives the request to Claude Code several times and checks each result against the tutorial's original JDL. Then it builds and tests the app.

These evals run on your machine with your own Claude credentials. No keys are stored in this repo or in GitHub.

## Use cases

| Eval | The app | What it covers |
|---|---|---|
| `flickr2-react` | Photo gallery from [Integrate React Native and Spring Boot Securely](https://developer.okta.com/blog/2022/10/12/integrate-react-native-and-spring-boot-securely) and [Full Stack Java with React, Spring Boot, and JHipster](https://developer.okta.com/blog/2021/11/22/full-stack-java) | React monolith, OAuth 2.0, English and Spanish, image blobs, relationships to User, mixed pagination |
| `blog-angular` | Blog from the [Ultimate JHipster Workshop](https://github.com/oktadev/ultimate-jhipster-workshop) | Angular monolith, JWT, English and Spanish, min lengths, many-to-many, infinite scroll |
| `space-angular` | Space app from [Build a Secure Micronaut and Angular App with JHipster](https://developer.okta.com/blog/2020/08/17/micronaut-jhipster-heroku) | Angular monolith, OAuth 2.0, an enum, one-to-one, LocalDate |
| `reactive-microservices` | [Reactive Java Microservices with Spring Boot and JHipster](https://developer.okta.com/blog/2021/01/20/reactive-java-microservices) | Vue gateway, Neo4j and MongoDB microservices, Eureka, Gradle, Docker Compose |
| `micro-frontends` | [Micro Frontends for Java Microservices](https://developer.okta.com/blog/2022/10/10/micro-frontends-java-microservices) | React micro frontends, Consul, Docker Compose, and Kubernetes |

Each eval folder has:

- `eval.toml`: the use case, the request (or an MCP prompt and its arguments), the tool calls to expect, and the checks
- `expected.jdl`: the tutorial's JDL. Its header comment names the source and anything changed for the current JHipster.

## Setup

You need Node 20+, Java 21, Docker, Python 3.11+, Claude Code, and JHipster on your `PATH` (`npm install -g generator-jhipster`).

```bash
npm install
```

Credentials come from your environment. Use either:

- `ANTHROPIC_API_KEY`, for an API key
- `CLAUDE_CODE_OAUTH_TOKEN`, for a Claude subscription token from `claude setup-token`

On macOS you can keep the token in your keychain instead:

```bash
claude setup-token
security add-generic-password -a "$USER" -s jhipster-mcp-evals -w
```

## Run

```bash
./run.py space-angular                          # 5 trials with Sonnet against jhipster-mcp@1.0.0
./run.py space-angular --trials 10 --model claude-opus-5-5
./run.py space-angular --server ../jhipster-mcp # test a local checkout or PR branch (run npm run build first)
./run.py space-angular --reference <dir>        # skip Claude and check an existing workspace, to test the checks
```

Each trial gets an empty workspace and a clean Claude Code config, so your CLAUDE.md, memory, and other MCP servers don't affect it. Claude can use jhipster-mcp and read or write files. It can't run `jhipster` directly, so the app has to come from the server.

## Reading a report

`runs/<eval>/<time>/report.md` starts with the pass rate. A table follows with one row for each expected step and check and one column for each trial. Failed trials are listed below the table, with the steps they missed, the checks that failed, any tools Claude was refused, and Claude's last message. Each trial's logs, tool calls (`claude.jsonl`), and workspace path are in its `trial-N/` folder.

```
# space-angular: 4/5 trials passed

| | Trial 1 | Trial 2 | Trial 3 | Trial 4 | Trial 5 | Pass rate |
|---|---|---|---|---|---|---|
| Step: generated the app with create_app_from_jdl | pass | pass | pass | pass | pass | 5/5 |
| Check: config and entities match the original app | pass | pass | **FAIL** | pass | pass | 4/5 |
| Check: ./mvnw verify passes (backend and frontend tests) | pass | pass | pass | pass | pass | 5/5 |
```

## How the checks work

- **Steps** come from Claude's tool calls, in order. Other calls may come between them.
- **`check.py matches`** generates the eval's `expected.jdl` with your JHipster (cached after the first run). It then compares each app's `.yo-rc.json` config and `.jhipster/*.json` entities with what Claude built: fields, types, validations, enum values, relationships, display fields, pagination, DTOs, services, and microservice assignment. Any difference is printed.
- **Build checks** run the generated app's own build and tests.

## Add an eval

1. Create `evals/<name>/` with an `expected.jdl` from the tutorial's repo.
2. Write the request in `eval.toml` the way a developer would ask for the app. Name every field, type, validation, and relationship that `check.py matches` compares. Use `{workspace}` for the trial's directory.
3. To test an MCP prompt instead of a plain request, set `prompt = "<name>"` and put its arguments in an `[args]` table.
4. Run `--reference` against an app generated from `expected.jdl`. If it fails, the checks are wrong.
