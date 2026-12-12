
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import "./App.css";
import App from "./App";

import { setupInterceptors } from "./api/interceptors";
import AppSnackbarProvider from "./components/providers/AppSnackbarProvider";

// Initialize Axios Interceptors
setupInterceptors();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <AppSnackbarProvider>
      <App />
    </AppSnackbarProvider>
  </StrictMode>
);
