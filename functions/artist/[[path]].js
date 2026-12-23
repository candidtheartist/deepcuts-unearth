// deepcuts.space/artist/<id>/<words>: see share/README.md.
import { answer } from "../../share/page.js";

export const onRequestGet = (context) => answer(context, "artist");
