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
      profileForm: { name: "", contact_details: "", password: "" },

      // Admin state
      adminTab: "dashboard",
      adminStats: { total_treks: 0, total_users: 0, total_staff: 0, total_bookings: 0 },
      adminCharts: { popular_treks: [], booking_status_counts: {} },
      popularChartInstance: null,
      statusChartInstance: null,
      adminTreks: [],
      adminStaff: [],
      adminUsers: [],
      adminBookings: [],
      adminTrekSearch: "",
      adminStaffSearch: "",
      adminUserSearch: "",
      adminBookingSearch: "",
      trekForm: {
        id: null,
        name: "",
        location: "",
        difficulty: "Moderate",
        duration: 3,
        available_slots: 20,
        assigned_staff_id: "",
        status: "Open",
        start_date: "",
        end_date: "",
        instructions: "",
      },
      staffForm: { name: "", email: "", contact_details: "", password: "" },

      // Staff state
      staffTab: "dashboard",
      staffStats: { assigned_treks_count: 0, total_registered_users: 0 },
      staffTreks: [],
      selectedTrekParticipants: null,

      // User state
      userTab: "treks",
      userTreks: [],
      treksCached: false,
      userBookings: [],
      trekFilter: { q: "", difficulty: "", location: "", duration: "" },
      exportState: { loading: false, ready: false, taskId: "", downloadUrl: "" },
    };
  },

  mounted() {
    if (this.token && this.user) {
      this.initAfterLogin();
    }
  },

  methods: {
    showAlert(message, type = "success") {
      this.alert = { message, type };
    },

    statusBadge(status) {
      const map = {
        Open: "bg-success",
        Approved: "bg-info text-dark",
        Pending: "bg-warning text-dark",
        Closed: "bg-secondary",
        Completed: "bg-primary",
        Booked: "bg-success",
        Cancelled: "bg-danger",
      };
      return map[status] || "bg-secondary";
    },

    formatDate(isoStr) {
      if (!isoStr) return "-";
      return isoStr.slice(0, 10);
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
        await this.initAfterLogin();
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
      this.destroyCharts();
      this.selectedTrekParticipants = null;
    },

    async initAfterLogin() {
      this.profileForm = {
        name: this.user.name,
        contact_details: this.user.contact_details || "",
        password: "",
      };
      if (this.user.role === "admin") {
        this.adminTab = "dashboard";
        await Promise.all([this.loadAdminDashboard(), this.loadAdminStaff()]);
      } else if (this.user.role === "staff") {
        this.staffTab = "dashboard";
        await this.loadStaffDashboard();
      } else if (this.user.role === "user") {
        this.userTab = "treks";
        await Promise.all([this.loadUserTreks(), this.loadUserBookings()]);
      }
    },

    async updateProfile() {
      try {
        const data = await this.apiFetch("/api/profile", {
          method: "PUT",
          body: JSON.stringify(this.profileForm),
        });
        this.user = data.user;
        localStorage.setItem("tma_user", JSON.stringify(this.user));
        this.profileForm.password = "";
        this.showAlert("Profile updated successfully.", "success");
      } catch (err) {
        this.showAlert(err.message, "danger");
      }
    },

    // --- ADMIN METHODS ---
    async switchAdminTab(tab) {
      this.adminTab = tab;
      if (tab === "dashboard") await this.loadAdminDashboard();
      if (tab === "treks") await Promise.all([this.loadAdminTreks(), this.loadAdminStaff()]);
      if (tab === "staff") await this.loadAdminStaff();
      if (tab === "users") await this.loadAdminUsers();
      if (tab === "bookings") await this.loadAdminBookings();
    },

    async loadAdminDashboard() {
      try {
        const data = await this.apiFetch("/api/admin/dashboard");
        this.adminStats = data.stats;
        this.adminCharts = data.charts;
        this.$nextTick(() => this.renderCharts());
      } catch (err) {
        this.showAlert(err.message, "danger");
      }
    },

    destroyCharts() {
      if (this.popularChartInstance) {
        this.popularChartInstance.destroy();
        this.popularChartInstance = null;
      }
      if (this.statusChartInstance) {
        this.statusChartInstance.destroy();
        this.statusChartInstance = null;
      }
    },

    renderCharts() {
      this.destroyCharts();
      const popularEl = document.getElementById("popularTreksChart");
      const statusEl = document.getElementById("bookingStatusChart");
      if (!popularEl || !statusEl) return;

      const popular = this.adminCharts.popular_treks || [];
      this.popularChartInstance = new Chart(popularEl, {
        type: "bar",
        data: {
          labels: popular.map((p) => p.name),
          datasets: [
            {
              label: "Active / Completed Bookings",
              data: popular.map((p) => p.bookings),
              backgroundColor: "#198754",
            },
          ],
        },
        options: {
          responsive: true,
          scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
        },
      });

      const counts = this.adminCharts.booking_status_counts || {};
      const labels = Object.keys(counts);
      const values = Object.values(counts);
      this.statusChartInstance = new Chart(statusEl, {
        type: "doughnut",
        data: {
          labels: labels.length ? labels : ["No Bookings"],
          datasets: [
            {
              data: values.length ? values : [1],
              backgroundColor: labels.length
                ? ["#198754", "#dc3545", "#0d6efd"]
                : ["#e9ecef"],
            },
          ],
        },
        options: { responsive: true },
      });
    },

    async loadAdminTreks() {
      try {
        const q = encodeURIComponent(this.adminTrekSearch || "");
        const data = await this.apiFetch(`/api/admin/treks?q=${q}`);
        this.adminTreks = data.treks;
      } catch (err) {
        this.showAlert(err.message, "danger");
      }
    },

    resetTrekForm() {
      this.trekForm = {
        id: null,
        name: "",
        location: "",
        difficulty: "Moderate",
        duration: 3,
        available_slots: 20,
        assigned_staff_id: "",
        status: "Open",
        start_date: "",
        end_date: "",
        instructions: "",
      };
    },

    editTrek(t) {
      this.trekForm = {
        id: t.id,
        name: t.name,
        location: t.location,
        difficulty: t.difficulty,
        duration: t.duration,
        available_slots: t.available_slots,
        assigned_staff_id: t.assigned_staff_id || "",
        status: t.status,
        start_date: t.start_date,
        end_date: t.end_date,
        instructions: t.instructions || "",
      };
    },

    async saveTrek() {
      try {
        if (this.trekForm.id) {
          await this.apiFetch(`/api/admin/treks/${this.trekForm.id}`, {
            method: "PUT",
            body: JSON.stringify(this.trekForm),
          });
          this.showAlert("Trek updated successfully.", "success");
        } else {
          await this.apiFetch("/api/admin/treks", {
            method: "POST",
            body: JSON.stringify(this.trekForm),
          });
          this.showAlert("Trek created successfully.", "success");
        }
        this.resetTrekForm();
        await this.loadAdminTreks();
      } catch (err) {
        this.showAlert(err.message, "danger");
      }
    },

    async deleteTrek(trekId) {
      if (!confirm("Delete this trek?")) return;
      try {
        await this.apiFetch(`/api/admin/treks/${trekId}`, { method: "DELETE" });
        this.showAlert("Trek removed.", "success");
        await this.loadAdminTreks();
      } catch (err) {
        this.showAlert(err.message, "danger");
      }
    },

    async loadAdminStaff() {
      try {
        const q = encodeURIComponent(this.adminStaffSearch || "");
        const data = await this.apiFetch(`/api/admin/staff?q=${q}`);
        this.adminStaff = data.staff;
      } catch (err) {
        this.showAlert(err.message, "danger");
      }
    },

    async createStaff() {
      try {
        await this.apiFetch("/api/admin/staff", {
          method: "POST",
          body: JSON.stringify(this.staffForm),
        });
        this.staffForm = { name: "", email: "", contact_details: "", password: "" };
        this.showAlert("Trek staff created successfully.", "success");
        await this.loadAdminStaff();
      } catch (err) {
        this.showAlert(err.message, "danger");
      }
    },

    async loadAdminUsers() {
      try {
        const q = encodeURIComponent(this.adminUserSearch || "");
        const data = await this.apiFetch(`/api/admin/users?role=user&q=${q}`);
        this.adminUsers = data.users;
      } catch (err) {
        this.showAlert(err.message, "danger");
      }
    },

    async toggleUserStatus(targetUser, updates) {
      try {
        await this.apiFetch(`/api/admin/users/${targetUser.id}/status`, {
          method: "PATCH",
          body: JSON.stringify(updates),
        });
        this.showAlert(`Updated status for ${targetUser.name}.`, "success");
        if (this.adminTab === "staff") await this.loadAdminStaff();
        if (this.adminTab === "users") await this.loadAdminUsers();
      } catch (err) {
        this.showAlert(err.message, "danger");
      }
    },

    async loadAdminBookings() {
      try {
        const q = encodeURIComponent(this.adminBookingSearch || "");
        const data = await this.apiFetch(`/api/admin/bookings?q=${q}`);
        this.adminBookings = data.bookings;
      } catch (err) {
        this.showAlert(err.message, "danger");
      }
    },

    // --- STAFF METHODS ---
    async loadStaffDashboard() {
      try {
        const data = await this.apiFetch("/api/staff/dashboard");
        this.staffStats = data.stats;
        this.staffTreks = data.treks.map((t) => ({
          ...t,
          edit_slots: t.available_slots,
          edit_status: t.status === "Pending" || t.status === "Approved" ? "Open" : t.status,
        }));
      } catch (err) {
        this.showAlert(err.message, "danger");
      }
    },

    async updateStaffTrek(trek) {
      try {
        await this.apiFetch(`/api/staff/treks/${trek.id}`, {
          method: "PUT",
          body: JSON.stringify({
            available_slots: trek.edit_slots,
            status: trek.edit_status,
          }),
        });
        this.showAlert(`Trek "${trek.name}" updated.`, "success");
        await this.loadStaffDashboard();
      } catch (err) {
        this.showAlert(err.message, "danger");
      }
    },

    async viewParticipants(trekId) {
      try {
        const data = await this.apiFetch(`/api/staff/treks/${trekId}/participants`);
        this.selectedTrekParticipants = data;
      } catch (err) {
        this.showAlert(err.message, "danger");
      }
    },

    // --- USER METHODS ---
    async switchUserTab(tab) {
      this.userTab = tab;
      if (tab === "treks") await Promise.all([this.loadUserTreks(), this.loadUserBookings()]);
      if (tab === "bookings") await this.loadUserBookings();
    },

    async loadUserTreks() {
      try {
        const params = new URLSearchParams();
        if (this.trekFilter.q) params.set("q", this.trekFilter.q);
        if (this.trekFilter.difficulty) params.set("difficulty", this.trekFilter.difficulty);
        if (this.trekFilter.location) params.set("location", this.trekFilter.location);
        if (this.trekFilter.duration) params.set("duration", this.trekFilter.duration);

        const data = await this.apiFetch(`/api/treks?${params.toString()}`);
        this.userTreks = data.treks;
        this.treksCached = Boolean(data.cached);
      } catch (err) {
        this.showAlert(err.message, "danger");
      }
    },

    resetUserFilter() {
      this.trekFilter = { q: "", difficulty: "", location: "", duration: "" };
      this.loadUserTreks();
    },

    async loadUserBookings() {
      try {
        const data = await this.apiFetch("/api/bookings");
        this.userBookings = data.bookings;
      } catch (err) {
        this.showAlert(err.message, "danger");
      }
    },

    isAlreadyBooked(trekId) {
      return this.userBookings.some((b) => b.trek_id === trekId && b.status === "Booked");
    },

    async bookTrek(trekId) {
      try {
        await this.apiFetch("/api/bookings", {
          method: "POST",
          body: JSON.stringify({ trek_id: trekId }),
        });
        this.showAlert("Trek booked successfully!", "success");
        await Promise.all([this.loadUserTreks(), this.loadUserBookings()]);
      } catch (err) {
        this.showAlert(err.message, "danger");
      }
    },

    async cancelBooking(bookingId) {
      if (!confirm("Cancel this booking?")) return;
      try {
        await this.apiFetch(`/api/bookings/${bookingId}/cancel`, { method: "PATCH" });
        this.showAlert("Booking cancelled.", "info");
        await Promise.all([this.loadUserTreks(), this.loadUserBookings()]);
      } catch (err) {
        this.showAlert(err.message, "danger");
      }
    },

    async triggerCsvExport() {
      this.exportState = { loading: true, ready: false, taskId: "", downloadUrl: "" };
      try {
        const start = await this.apiFetch("/api/bookings/export", { method: "POST" });
        this.exportState.taskId = start.task_id;
        this.pollCsvExport(start.task_id);
      } catch (err) {
        this.exportState.loading = false;
        this.showAlert(err.message, "danger");
      }
    },

    async pollCsvExport(taskId) {
      const check = async () => {
        try {
          const statusData = await this.apiFetch(`/api/bookings/export/${taskId}`);
          if (statusData.status === "SUCCESS") {
            this.exportState.loading = false;
            this.exportState.ready = true;
            this.exportState.downloadUrl = statusData.download_url;
            this.showAlert(
              `CSV export complete (${statusData.row_count} records). Click "Download CSV" to save it.`,
              "success"
            );
          } else if (statusData.status === "FAILURE") {
            this.exportState.loading = false;
            this.showAlert(statusData.error || "CSV export failed.", "danger");
          } else {
            setTimeout(check, 1000);
          }
        } catch (err) {
          this.exportState.loading = false;
          this.showAlert(err.message, "danger");
        }
      };
      setTimeout(check, 800);
    },

    async downloadCsvExport() {
      if (!this.exportState.downloadUrl) return;
      try {
        const res = await fetch(this.exportState.downloadUrl, {
          headers: { Authorization: "Bearer " + this.token },
        });
        if (!res.ok) throw new Error("Failed to download CSV file.");
        const blob = await res.blob();
        const url = window.URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = "my_trekking_history.csv";
        document.body.appendChild(link);
        link.click();
        link.remove();
        window.URL.revokeObjectURL(url);
      } catch (err) {
        this.showAlert(err.message, "danger");
      }
    },
  },
}).mount("#app");
