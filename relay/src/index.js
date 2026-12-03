// The Worker itself. Everything it does is in relay.js: a Worker's main module may export only its handlers
// (anything else it exports is taken for another entry point and refused), so the parts the tests use live there.
import { handle, startBuilds } from "./relay.js";

export default {
  async fetch(request, env) {
    return handle(request, env);
  },
  async scheduled(event, env, ctx) {
    ctx.waitUntil(startBuilds(new Date(event.scheduledTime), env));
  },
};
