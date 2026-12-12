
import { useEffect, type ReactNode } from "react";

import {
  SnackbarProvider,
  useSnackbar,
} from "notistack";

import { registerErrorNotifier } from "../../api/error-handler";

interface AppSnackbarProviderProps {
  children: ReactNode;
}

// Connect Notistack to global error handler
const SnackbarRegistrar = () => {
  const { enqueueSnackbar } = useSnackbar();

  useEffect(() => {
    registerErrorNotifier((message) => {
      enqueueSnackbar(message, {
        variant: "error",
        autoHideDuration: 4000,
        preventDuplicate: true,
      });
    });

    return () => {
      registerErrorNotifier(null);
    };
  }, [enqueueSnackbar]);

  return null;
};

// Global Snackbar Provider
const AppSnackbarProvider = ({
  children,
}: AppSnackbarProviderProps) => {
  return (
    <SnackbarProvider
      maxSnack={3}
      autoHideDuration={4000}
      preventDuplicate
      anchorOrigin={{
        vertical: "bottom",
        horizontal: "right",
      }}
    >
      <SnackbarRegistrar />
      {children}
    </SnackbarProvider>
  );
};

export default AppSnackbarProvider;
