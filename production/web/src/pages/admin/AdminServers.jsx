import { useState, useEffect } from "react";
import axios from "axios";
import { motion } from "framer-motion";
import { Plus, Edit, Trash2, Server, Check, X, RefreshCw } from "lucide-react";
import { toast } from "sonner";

import { AdminLayout } from "./AdminDashboard";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { Button } from "../../components/ui/button";
import { Input } from "../../components/ui/input";
import { Label } from "../../components/ui/label";
import { Badge } from "../../components/ui/badge";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../../components/ui/select";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "../../components/ui/dialog";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "../../components/ui/table";
import { API, useAdminAuth } from "../../App";

const AdminServers = () => {
  const { token } = useAdminAuth();
  const [servers, setServers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editingServer, setEditingServer] = useState(null);
  const [formData, setFormData] = useState({
    name: "",
    country: "",
    country_code: "",
    host: "",
    ssh_port: 22,
    ssh_user: "root",
    openvpn_port: 1194,
    protocol: "UDP",
    max_clients: 100,
    status: "active"
  });

  useEffect(() => {
    if (token) {
      axios.defaults.headers.common["Authorization"] = `Bearer ${token}`;
      fetchServers();
    }
  }, [token]);

  const fetchServers = async () => {
    try {
      const response = await axios.get(`${API}/admin/servers`);
      setServers(response.data);
    } catch (error) {
      toast.error("Failed to load servers");
    } finally {
      setLoading(false);
    }
  };

  const openCreateDialog = () => {
    setEditingServer(null);
    setFormData({
      name: "",
      country: "",
      country_code: "",
      host: "",
      ssh_port: 22,
      ssh_user: "root",
      openvpn_port: 1194,
      protocol: "UDP",
      max_clients: 100,
      status: "active"
    });
    setDialogOpen(true);
  };

  const openEditDialog = (server) => {
    setEditingServer(server);
    setFormData({
      name: server.name,
      country: server.country,
      country_code: server.country_code,
      host: server.host,
      ssh_port: server.ssh_port,
      ssh_user: server.ssh_user,
      openvpn_port: server.openvpn_port,
      protocol: server.protocol,
      max_clients: server.max_clients,
      status: server.status
    });
    setDialogOpen(true);
  };

  const handleSubmit = async () => {
    try {
      if (editingServer) {
        await axios.put(`${API}/admin/servers/${editingServer.id}`, formData);
        toast.success("Server updated");
      } else {
        await axios.post(`${API}/admin/servers`, formData);
        toast.success("Server created");
      }
      setDialogOpen(false);
      fetchServers();
    } catch (error) {
      toast.error(error.response?.data?.detail || "Operation failed");
    }
  };

  const handleDelete = async (serverId) => {
    if (!confirm("Are you sure you want to delete this server?")) return;

    try {
      await axios.delete(`${API}/admin/servers/${serverId}`);
      toast.success("Server deleted");
      fetchServers();
    } catch (error) {
      toast.error(error.response?.data?.detail || "Delete failed");
    }
  };

  const getStatusBadge = (status) => {
    const colors = {
      active: "bg-green-500/10 text-green-600 dark:text-green-400",
      maintenance: "bg-amber-500/10 text-amber-600 dark:text-amber-400",
      disabled: "bg-red-500/10 text-red-600 dark:text-red-400"
    };
    return <Badge variant="outline" className={colors[status]}>{status}</Badge>;
  };

  return (
    <AdminLayout title="Servers">
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <p className="text-muted-foreground">Manage VPN servers</p>
          <Button onClick={openCreateDialog} data-testid="add-server-btn">
            <Plus className="w-5 h-5 mr-2" />
            Add Server
          </Button>
        </div>

        <Card>
          <CardContent className="p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Name</TableHead>
                  <TableHead>Country</TableHead>
                  <TableHead>Host</TableHead>
                  <TableHead>Protocol</TableHead>
                  <TableHead>Clients</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {servers.map((server) => (
                  <TableRow key={server.id}>
                    <TableCell className="font-medium">{server.name}</TableCell>
                    <TableCell>
                      <div className="flex items-center gap-2">
                        <span className={`fi fi-${server.country_code?.toLowerCase()}`}></span>
                        {server.country}
                      </div>
                    </TableCell>
                    <TableCell className="font-mono text-sm">{server.host}</TableCell>
                    <TableCell>{server.protocol}:{server.openvpn_port}</TableCell>
                    <TableCell>{server.current_clients}/{server.max_clients}</TableCell>
                    <TableCell>{getStatusBadge(server.status)}</TableCell>
                    <TableCell className="text-right">
                      <div className="flex justify-end gap-2">
                        <Button size="sm" variant="ghost" onClick={() => openEditDialog(server)}>
                          <Edit className="w-4 h-4" />
                        </Button>
                        <Button size="sm" variant="ghost" onClick={() => handleDelete(server.id)}>
                          <Trash2 className="w-4 h-4 text-destructive" />
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
                {servers.length === 0 && (
                  <TableRow>
                    <TableCell colSpan={7} className="text-center py-8 text-muted-foreground">
                      No servers found
                    </TableCell>
                  </TableRow>
                )}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      </div>

      {/* Server Dialog */}
      <Dialog open={dialogOpen} onOpenChange={setDialogOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>{editingServer ? "Edit Server" : "Add Server"}</DialogTitle>
          </DialogHeader>
          <div className="space-y-4 py-4">
            <div className="grid grid-cols-2 gap-4">
              <div className="space-y-2">
                <Label>Name</Label>
                <Input
                  value={formData.name}
                  onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                  placeholder="NL-1"
                  data-testid="server-name"
                />
              </div>
              <div className="space-y-2">
                <Label>Country Code</Label>
                <Input
                  value={formData.country_code}
                  onChange={(e) => setFormData({ ...formData, country_code: e.target.value.toUpperCase() })}
                  placeholder="NL"
                  maxLength={2}
                  data-testid="server-country-code"
                />
              </div>
            </div>
            <div className="space-y-2">
              <Label>Country</Label>
              <Input
                value={formData.country}
                onChange={(e) => setFormData({ ...formData, country: e.target.value })}
                placeholder="Netherlands"
                data-testid="server-country"
              />
            </div>
            <div className="space-y-2">
              <Label>Host</Label>
              <Input
                value={formData.host}
                onChange={(e) => setFormData({ ...formData, host: e.target.value })}
                placeholder="nl1.vpn.example.com"
                data-testid="server-host"
              />
            </div>
            <div className="grid grid-cols-2 gap-4">
              <div className="space-y-2">
                <Label>Protocol</Label>
                <Select value={formData.protocol} onValueChange={(v) => setFormData({ ...formData, protocol: v })}>
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="UDP">UDP</SelectItem>
                    <SelectItem value="TCP">TCP</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-2">
                <Label>OpenVPN Port</Label>
                <Input
                  type="number"
                  value={formData.openvpn_port}
                  onChange={(e) => setFormData({ ...formData, openvpn_port: parseInt(e.target.value) })}
                  data-testid="server-port"
                />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-4">
              <div className="space-y-2">
                <Label>Max Clients</Label>
                <Input
                  type="number"
                  value={formData.max_clients}
                  onChange={(e) => setFormData({ ...formData, max_clients: parseInt(e.target.value) })}
                  data-testid="server-max-clients"
                />
              </div>
              <div className="space-y-2">
                <Label>Status</Label>
                <Select value={formData.status} onValueChange={(v) => setFormData({ ...formData, status: v })}>
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="active">Active</SelectItem>
                    <SelectItem value="maintenance">Maintenance</SelectItem>
                    <SelectItem value="disabled">Disabled</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setDialogOpen(false)}>Cancel</Button>
            <Button onClick={handleSubmit} data-testid="save-server-btn">
              {editingServer ? "Update" : "Create"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </AdminLayout>
  );
};

export default AdminServers;
