import { loadLoginSession } from "@/session";

export const currentOperatorName = () => loadLoginSession()?.name || "";
