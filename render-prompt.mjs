// Gets a prompt from the jhipster-mcp server under test, the same way an MCP host does, and prints its text.
// usage: node render-prompt.mjs '<server command as JSON array>' <prompt name> '<arguments as JSON object>'
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';

const [command, name, args] = process.argv.slice(2);
const [cmd, ...cmdArgs] = JSON.parse(command);
const client = new Client({ name: 'jhipster-mcp-evals', version: '0.0.0' });
await client.connect(new StdioClientTransport({ command: cmd, args: cmdArgs, stderr: 'ignore' }));
try {
  const { messages } = await client.getPrompt({ name, arguments: JSON.parse(args) });
  process.stdout.write(messages.map((m) => m.content.text ?? '').join('\n\n'));
} finally {
  await client.close();
}
