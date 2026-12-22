export async function listedTools(route, params = {}) {
  const tools = [];
  let cursor;
  let id = 1;
  for (;;) {
    const listed = await route({
      id: id++,
      method: "tools/list",
      params: cursor === undefined ? params : { ...params, cursor }
    });
    if (listed.error) throw new Error(listed.error.message);
    tools.push(...listed.result.tools);
    cursor = listed.result.nextCursor;
    if (!cursor) return tools;
  }
}
