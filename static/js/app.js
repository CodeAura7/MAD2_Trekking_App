const { createApp } = Vue;

createApp({
  data() {
    return {
      token: localStorage.getItem("tma_token") || "",
      user: JSON.parse(localStorage.getItem("tma_user") || "null"),
      loading: false,
      alert: { message: "", type: "info" },

      authTab: "login",
      loginForm: { email: "", password: "" },
      registerForm: { name: "", email: "", contact_details: "", password: "" },
    };
  },

  methods: {
    showAlert(message, type = "success") {
      this.alert = { message, type };
    },

    async apiFetch(url, options = {}) {
      const headers = Object.assign(
        { "Content-Type": "application/json" },
        options.headers || {}
      );
      if (this.token) {
        headers["Authorization"] = "Bearer " + this.token;
      }
      const res = await fetch(url, { ...options, headers });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        if (res.status === 401 && this.user) {
          this.logout();
        }
        throw new Error(data.error || "Request failed.");
      }
      return data;
    },

    async login() {
      this.loading = true;
      try {
        const data = await this.apiFetch("/api/auth/login", {
          method: "POST",
          body: JSON.stringify(this.loginForm),
        });
        this.token = data.access_token;
        this.user = data.user;
        localStorage.setItem("tma_token", this.token);
        localStorage.setItem("tma_user", JSON.stringify(this.user));
        this.loginForm = { email: "", password: "" };
        this.alert.message = "";
      } catch (err) {
        this.showAlert(err.message, "danger");
      } finally {
        this.loading = false;
      }
    },

    async register() {
      this.loading = true;
      try {
        await this.apiFetch("/api/auth/register", {
          method: "POST",
          body: JSON.stringify(this.registerForm),
        });
        this.showAlert("Registration successful! Please sign in.", "success");
        this.registerForm = { name: "", email: "", contact_details: "", password: "" };
        this.authTab = "login";
      } catch (err) {
        this.showAlert(err.message, "danger");
      } finally {
        this.loading = false;
      }
    },

    logout() {
      this.token = "";
      this.user = null;
      localStorage.removeItem("tma_token");
      localStorage.removeItem("tma_user");
    },
  },
}).mount("#app");
