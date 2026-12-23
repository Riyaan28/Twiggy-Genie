# MCP Inspector verification

Run the app and obtain a disposable token using the README. Open the Inspector
with the Streamable HTTP transport and the app's exact `/mcp` URL.
Set `Authorization` to `Bearer <eval token>`. The endpoint advertises resource
metadata and uses preissued bearer tokens. It has no OAuth sign-in endpoints.

1. List tools. Expect exactly eight.
2. Call `search_restaurants` with `{"city":"Bengaluru","limit":2}`.
3. With the vegetarian Bengaluru evaluation profile, call `add_to_cart` with
   `{"dish_id":"D0001","mode":"set","quantity":1}`.
4. Call `preview_order` and inspect the total and expiry. Treat the confirmation
   ID as sensitive. Obtain explicit approval before invoking `place_order`.

Phase 5 verified the official Inspector 2.5.0 CLI over real HTTP against the
Docker build and exercised list, search, add and preview. The Python SDK
also initialized, listed tools, and searched over real HTTP against Docker.
The automated contract test exercises authenticated initialization, tool schemas,
revocation, order placement, tracking, cancellation and transport parity.
The Inspector browser UI, Cursor and Claude Desktop were outside this verification.

[Official Inspector CLI documentation](https://github.com/modelcontextprotocol/inspector/blob/main/clients/cli/README.md)
