import { createContext, useContext } from "react";

export const EvaluatorAuthContext = createContext(null);

export function useEvaluatorAuth() {
  const context = useContext(EvaluatorAuthContext);
  if (!context) {
    throw new Error("useEvaluatorAuth must be used within EvaluatorAuthProvider");
  }
  return context;
}
