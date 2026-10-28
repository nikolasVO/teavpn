import { useState, useEffect } from "react";
import { useNavigate } from "react-router-dom";
import axios from "axios";
import { RefreshCw, Ban, Clock, Shield, Smartphone, Wifi, WifiOff, Trash2, Eye } from "lucide-react";
import { toast } from "sonner";

import { AdminLayout } from "./AdminDashboard";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "../../components/ui/card";
import { Button } from "../../components/ui/button";
import { Badge } from "../../components/ui/badge";
import { Input } from "../../components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../../components/ui/select";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "../../components/ui/dialog";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "../../components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../../components/ui/tabs";
import { API } from "../../App";

const AdminUsers = () => {
  const navigate = useNavigate();
  const [users, setUsers] = useState([]);
  const [certificates, setCertificates] = useState([]);
  const [sessions, setSessions] = useState([]);
  const [blockedAttempts, setBlockedAttempts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [statusFilter, setStatusFilter] = useState("all");
  const [extendDialogOpen, setExtendDialogOpen] = useState(false);
  const [selectedCert, setSelectedCert] = useState(null);
  const [extendDays, setExtendDays] = useState(30);
  const [activeTab, setActiveTab] = useState("users");

  useEffect(() => {
    fetchData();
  }, [statusFilter]);

  const fetchData = async () => {
    try {
      const token = localStorage.getItem("vpn_admin_token");
      const headers = { Authorization: `Bearer ${token}` };

      const [usersRes, certsRes, sessionsRes, blockedRes] = await Promise.all([
        axios.get(`${API}/admin/users`, { headers }),
        axios.get(`${API}/admin/certificates${statusFilter !== "all" ? `?status=${statusFilter}` : ""}`, { headers }),
        axios.get(`${API}/admin/vpn/sessions`, { headers }).catch(() => ({ data: { sessions: [], active_count: 0 } })),
        axios.get(`${API}/admin/vpn/blocked-attempts`, { headers }).catch(() => ({ data: { attempts: [] } }))
      ]);
      setUsers(usersRes.data);
      setCertificates(certsRes.data);
      setSessions(sessionsRes.data.sessions || []);
      setBlockedAttempts(blockedRes.data.attempts || []);
    } catch (error) {
      toast.error("Failed to load data");
    } finally {
      setLoading(false);
    }
  };

  const cleanupStaleSessions = async () => {
    try {
      const token = localStorage.getItem("vpn_admin_token");
      const res = await axios.post(`${API}/admin/vpn/cleanup-stale?hours=24`, null, {
        headers: { Authorization: `Bearer ${token}` }
      });
      toast.success(`Очищено ${res.data.cleaned} устаревших сессий`);
      fetchData();
    } catch (error) {
      toast.error("Ошибка очистки");
    }
  };

  const revokeCertificate = async (certId) => {
    if (!confirm("Are you sure you want to revoke this certificate?")) return;

    try {
      await axios.post(`${API}/admin/certificates/${certId}/revoke`);
      toast.success("Certificate revoked");
      fetchData();
    } catch (error) {
      toast.error(error.response?.data?.detail || "Revoke failed");
    }
  };

  const openExtendDialog = (cert) => {
    setSelectedCert(cert);
    setExtendDays(30);
    setExtendDialogOpen(true);
  };

  const extendCertificate = async () => {
    try {
      await axios.post(`${API}/admin/certificates/${selectedCert.id}/extend?days=${extendDays}`);
      toast.success("Certificate extended");
      setExtendDialogOpen(false);
      fetchData();
    } catch (error) {
      toast.error(error.response?.data?.detail || "Extend failed");
    }
  };

  const getStatusBadge = (status) => {
    const colors = {
      active: "bg-green-500/10 text-green-600 dark:text-green-400",
      expired: "bg-amber-500/10 text-amber-600 dark:text-amber-400",
      revoked: "bg-red-500/10 text-red-600 dark:text-red-400"
    };
    return <Badge variant="outline" className={colors[status]}>{status}</Badge>;
  };

  const formatDate = (dateStr) => {
    if (!dateStr) return "-";
    return new Date(dateStr).toLocaleDateString();
  };

  return (
    <AdminLayout title="Users & Certificates">
      <Tabs defaultValue="users" className="space-y-6">
        <TabsList>
          <TabsTrigger value="users">Users</TabsTrigger>
          <TabsTrigger value="certificates">Certificates</TabsTrigger>
          <TabsTrigger value="sessions">
            <Wifi className="w-4 h-4 mr-1" />
            Sessions ({sessions.filter(s => s.status === "active").length})
          </TabsTrigger>
        </TabsList>

        <TabsContent value="users" className="space-y-6">
          <Card>
            <CardContent className="p-0">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Имя</TableHead>
                    <TableHead>Telegram</TableHead>
                    <TableHead>ID</TableHead>
                    <TableHead>Сертификаты</TableHead>
                    <TableHead>Устройства</TableHead>
                    <TableHead>Баланс</TableHead>
                    <TableHead>Дата регистрации</TableHead>
                    <TableHead>Действия</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {users.map((user) => {
                    // Count active devices for this user
                    const userSessions = sessions.filter(s => s.user_id === user.id);
                    const activeDevices = userSessions.length;

                    return (
                    <TableRow
                      key={user.id}
                      className="cursor-pointer hover:bg-muted/50 transition-colors"
                      onClick={() => navigate(`/admin/users/${user.id}`)}
                      data-testid={`user-row-${user.id}`}
                    >
                      <TableCell className="font-medium">
                        {user.first_name || user.username || "Без имени"}
                      </TableCell>
                      <TableCell>
                        {user.username ? (
                          <a
                            href={`https://t.me/${user.username}`}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="text-blue-500 hover:underline"
                            onClick={(e) => e.stopPropagation()}
                          >
                            @{user.username}
                          </a>
                        ) : (
                          <span className="text-muted-foreground">—</span>
                        )}
                      </TableCell>
                      <TableCell className="font-mono text-xs text-muted-foreground">
                        {user.telegram_id?.replace("dev_", "") || "—"}
                      </TableCell>
                      <TableCell>
                        <Badge variant="outline" className="bg-green-500/10 text-green-600">
                          {user.active_certificates}/{user.certificates_count}
                        </Badge>
                      </TableCell>
                      <TableCell>
                        <Badge
                          variant="outline"
                          className={activeDevices > 0 ? "bg-blue-500/10 text-blue-600" : "bg-gray-500/10 text-gray-500"}
                        >
                          <Smartphone className="w-3 h-3 mr-1" />
                          {activeDevices}/4
                        </Badge>
                      </TableCell>
                      <TableCell>${(user.balance || 0).toFixed(2)}</TableCell>
                      <TableCell className="text-sm text-muted-foreground">{formatDate(user.created_at)}</TableCell>
                      <TableCell>
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={(e) => {
                            e.stopPropagation();
                            navigate(`/admin/users/${user.id}`);
                          }}
                        >
                          <Eye className="w-4 h-4" />
                        </Button>
                      </TableCell>
                    </TableRow>
                    );
                  })}
                  {users.length === 0 && (
                    <TableRow>
                      <TableCell colSpan={8} className="text-center py-8 text-muted-foreground">
                        Пользователи не найдены
                      </TableCell>
                    </TableRow>
                  )}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="certificates" className="space-y-6">
          <div className="flex items-center justify-between gap-4">
            <Select value={statusFilter} onValueChange={setStatusFilter}>
              <SelectTrigger className="w-40">
                <SelectValue placeholder="Filter by status" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All Status</SelectItem>
                <SelectItem value="active">Active</SelectItem>
                <SelectItem value="expired">Expired</SelectItem>
                <SelectItem value="revoked">Revoked</SelectItem>
              </SelectContent>
            </Select>
            <Button variant="outline" onClick={fetchData}>
              <RefreshCw className="w-4 h-4 mr-2" />
              Refresh
            </Button>
          </div>

          <Card>
            <CardContent className="p-0">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Пользователь</TableHead>
                    <TableHead>Сертификат</TableHead>
                    <TableHead>Сервер</TableHead>
                    <TableHead>Статус</TableHead>
                    <TableHead>Выдан</TableHead>
                    <TableHead>Истекает</TableHead>
                    <TableHead className="text-right">Действия</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {certificates.map((cert) => (
                    <TableRow key={cert.id}>
                      <TableCell>
                        <div className="flex flex-col">
                          <span className="font-medium">{cert.user_first_name || cert.user_username || "—"}</span>
                          {cert.user_username && (
                            <a href={`https://t.me/${cert.user_username}`} target="_blank" rel="noopener noreferrer" className="text-xs text-blue-500 hover:underline">
                              @{cert.user_username}
                            </a>
                          )}
                        </div>
                      </TableCell>
                      <TableCell className="font-mono text-xs">{cert.common_name}</TableCell>
                      <TableCell>
                        <div className="flex items-center gap-2">
                          <span className={`fi fi-${cert.server_country?.toLowerCase().slice(0, 2)}`}></span>
                          {cert.server_name}
                        </div>
                      </TableCell>
                      <TableCell>{getStatusBadge(cert.status)}</TableCell>
                      <TableCell className="text-sm">{formatDate(cert.issued_at)}</TableCell>
                      <TableCell className="text-sm">{formatDate(cert.expires_at)}</TableCell>
                      <TableCell className="text-right">
                        <div className="flex justify-end gap-2">
                          {cert.status === "active" && (
                            <>
                              <Button size="sm" variant="ghost" onClick={() => openExtendDialog(cert)}>
                                <Clock className="w-4 h-4 mr-1" />
                                Продлить
                              </Button>
                              <Button size="sm" variant="ghost" onClick={() => revokeCertificate(cert.id)}>
                                <Ban className="w-4 h-4 mr-1 text-destructive" />
                                Отозвать
                              </Button>
                            </>
                          )}
                        </div>
                      </TableCell>
                    </TableRow>
                  ))}
                  {certificates.length === 0 && (
                    <TableRow>
                      <TableCell colSpan={7} className="text-center py-8 text-muted-foreground">
                        Сертификаты не найдены
                      </TableCell>
                    </TableRow>
                  )}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </TabsContent>

        {/* Sessions Tab */}
        <TabsContent value="sessions" className="space-y-6">
          <div className="flex justify-between items-center">
            <div>
              <h3 className="text-lg font-semibold">Активные VPN сессии</h3>
              <p className="text-sm text-muted-foreground">
                Лимит: 2 устройства на сертификат
              </p>
            </div>
            <Button variant="outline" onClick={cleanupStaleSessions}>
              <Trash2 className="w-4 h-4 mr-2" />
              Очистить устаревшие
            </Button>
          </div>

          <Card>
            <CardHeader>
              <CardTitle>Активные подключения ({sessions.filter(s => s.status === "active").length})</CardTitle>
            </CardHeader>
            <CardContent className="p-0">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Пользователь</TableHead>
                    <TableHead>Сертификат</TableHead>
                    <TableHead>IP</TableHead>
                    <TableHead>Статус</TableHead>
                    <TableHead>Подключён</TableHead>
                    <TableHead>Последняя активность</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {sessions.map((session) => (
                    <TableRow key={session.id}>
                      <TableCell>{session.user_name || "Unknown"}</TableCell>
                      <TableCell className="font-mono text-xs">{session.common_name}</TableCell>
                      <TableCell className="font-mono text-sm">{session.client_ip}</TableCell>
                      <TableCell>
                        {session.status === "active" ? (
                          <Badge className="bg-green-500/20 text-green-600">
                            <Wifi className="w-3 h-3 mr-1" />
                            Online
                          </Badge>
                        ) : (
                          <Badge variant="outline">
                            <WifiOff className="w-3 h-3 mr-1" />
                            {session.status}
                          </Badge>
                        )}
                      </TableCell>
                      <TableCell className="text-sm">{formatDate(session.connected_at)}</TableCell>
                      <TableCell className="text-sm">{formatDate(session.last_seen)}</TableCell>
                    </TableRow>
                  ))}
                  {sessions.length === 0 && (
                    <TableRow>
                      <TableCell colSpan={6} className="text-center py-8 text-muted-foreground">
                        Нет активных сессий
                      </TableCell>
                    </TableRow>
                  )}
                </TableBody>
              </Table>
            </CardContent>
          </Card>

          {blockedAttempts.length > 0 && (
            <Card className="border-red-500/30">
              <CardHeader>
                <CardTitle className="text-red-600">Заблокированные попытки подключения</CardTitle>
                <CardDescription>Превышен лимит устройств</CardDescription>
              </CardHeader>
              <CardContent className="p-0">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Сертификат</TableHead>
                      <TableHead>IP</TableHead>
                      <TableHead>Причина</TableHead>
                      <TableHead>Время</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {blockedAttempts.slice(0, 20).map((attempt) => (
                      <TableRow key={attempt.id}>
                        <TableCell className="font-mono text-xs">{attempt.common_name}</TableCell>
                        <TableCell className="font-mono text-sm">{attempt.client_ip}</TableCell>
                        <TableCell className="text-sm text-red-600">{attempt.reason}</TableCell>
                        <TableCell className="text-sm">{formatDate(attempt.timestamp)}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>
          )}
        </TabsContent>
      </Tabs>

      {/* Extend Dialog */}
      <Dialog open={extendDialogOpen} onOpenChange={setExtendDialogOpen}>
        <DialogContent className="max-w-sm">
          <DialogHeader>
            <DialogTitle>Extend Certificate</DialogTitle>
          </DialogHeader>
          <div className="space-y-4 py-4">
            {selectedCert && (
              <div className="p-4 rounded-lg bg-muted">
                <p className="font-mono text-sm">{selectedCert.common_name}</p>
                <p className="text-sm text-muted-foreground mt-1">
                  Current expiry: {formatDate(selectedCert.expires_at)}
                </p>
              </div>
            )}
            <div className="space-y-2">
              <label className="text-sm font-medium">Extend by (days)</label>
              <Input
                type="number"
                value={extendDays}
                onChange={(e) => setExtendDays(parseInt(e.target.value))}
                min={1}
                max={365}
              />
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setExtendDialogOpen(false)}>Cancel</Button>
            <Button onClick={extendCertificate}>Extend</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </AdminLayout>
  );
};

export default AdminUsers;
