import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";

import "./App.css";
import App from "./App";

import { setupInterceptors } from "./api/interceptors";
import AppSnackbarProvider from "./components/providers/AppSnackbarProvider";
import { AuthProvider } from "./auth/AuthContext";

setupInterceptors();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <AppSnackbarProvider>
      <BrowserRouter>
        <AuthProvider>
          <App />
        </AuthProvider>
      </BrowserRouter>
    </AppSnackbarProvider>
  </StrictMode>,
);
