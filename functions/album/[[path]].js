// deepcuts.space/album/<id>/<words>: see share/README.md.
import { answer } from "../../share/page.js";

export const onRequestGet = (context) => answer(context, "album");
