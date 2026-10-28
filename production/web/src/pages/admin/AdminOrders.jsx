import { useState, useEffect } from "react";
import axios from "axios";
import { RefreshCw, Eye, Search } from "lucide-react";
import { toast } from "sonner";

import { AdminLayout } from "./AdminDashboard";
import { Card, CardContent } from "../../components/ui/card";
import { Button } from "../../components/ui/button";
import { Input } from "../../components/ui/input";
import { Badge } from "../../components/ui/badge";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../../components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "../../components/ui/table";
import { API } from "../../App";

const AdminOrders = () => {
  const [orders, setOrders] = useState([]);
  const [loading, setLoading] = useState(true);
  const [statusFilter, setStatusFilter] = useState("all");

  useEffect(() => {
    fetchOrders();
  }, [statusFilter]);

  const fetchOrders = async () => {
    try {
      const params = statusFilter !== "all" ? `?status=${statusFilter}` : "";
      const response = await axios.get(`${API}/admin/orders${params}`);
      setOrders(response.data);
    } catch (error) {
      toast.error("Failed to load orders");
    } finally {
      setLoading(false);
    }
  };

  const reissueOrder = async (orderId) => {
    try {
      await axios.post(`${API}/admin/orders/${orderId}/reissue`);
      toast.success("Certificates reissued");
      fetchOrders();
    } catch (error) {
      toast.error(error.response?.data?.detail || "Reissue failed");
    }
  };

  const getStatusBadge = (status) => {
    const colors = {
      pending: "bg-slate-500/10 text-slate-600 dark:text-slate-400",
      paid: "bg-blue-500/10 text-blue-600 dark:text-blue-400",
      provisioning: "bg-amber-500/10 text-amber-600 dark:text-amber-400",
      delivered: "bg-green-500/10 text-green-600 dark:text-green-400",
      failed: "bg-red-500/10 text-red-600 dark:text-red-400",
      refunded: "bg-purple-500/10 text-purple-600 dark:text-purple-400"
    };
    return <Badge variant="outline" className={colors[status]}>{status}</Badge>;
  };

  const formatDate = (dateStr) => {
    if (!dateStr) return "-";
    return new Date(dateStr).toLocaleString();
  };

  return (
    <AdminLayout title="Orders">
      <div className="space-y-6">
        <div className="flex items-center justify-between gap-4 flex-wrap">
          <p className="text-muted-foreground">Manage customer orders</p>
          <div className="flex items-center gap-4">
            <Select value={statusFilter} onValueChange={setStatusFilter}>
              <SelectTrigger className="w-40">
                <SelectValue placeholder="Filter by status" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All Status</SelectItem>
                <SelectItem value="pending">Pending</SelectItem>
                <SelectItem value="paid">Paid</SelectItem>
                <SelectItem value="delivered">Delivered</SelectItem>
                <SelectItem value="failed">Failed</SelectItem>
              </SelectContent>
            </Select>
            <Button variant="outline" onClick={fetchOrders}>
              <RefreshCw className="w-4 h-4 mr-2" />
              Refresh
            </Button>
          </div>
        </div>

        <Card>
          <CardContent className="p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>User</TableHead>
                  <TableHead>Plan</TableHead>
                  <TableHead>Server</TableHead>
                  <TableHead>Amount</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Created</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {orders.map((order) => (
                  <TableRow key={order.id}>
                    <TableCell>
                      <div>
                        <p className="font-medium">@{order.user_username || "unknown"}</p>
                        <p className="text-xs text-muted-foreground">{order.user_telegram_id}</p>
                      </div>
                    </TableCell>
                    <TableCell>{order.plan_name}</TableCell>
                    <TableCell>{order.server_name}</TableCell>
                    <TableCell className="font-medium">${order.amount?.toFixed(2)} {order.currency}</TableCell>
                    <TableCell>{getStatusBadge(order.status)}</TableCell>
                    <TableCell className="text-sm">{formatDate(order.created_at)}</TableCell>
                    <TableCell className="text-right">
                      {(order.status === "delivered" || order.status === "failed") && (
                        <Button size="sm" variant="ghost" onClick={() => reissueOrder(order.id)}>
                          <RefreshCw className="w-4 h-4 mr-1" />
                          Reissue
                        </Button>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
                {orders.length === 0 && (
                  <TableRow>
                    <TableCell colSpan={7} className="text-center py-8 text-muted-foreground">
                      No orders found
                    </TableCell>
                  </TableRow>
                )}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      </div>
    </AdminLayout>
  );
};

export default AdminOrders;
