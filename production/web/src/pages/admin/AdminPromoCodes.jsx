import { useState, useEffect } from "react";
import axios from "axios";
import { Plus, Trash2, Tag, Percent, DollarSign } from "lucide-react";
import { toast } from "sonner";

import { AdminLayout } from "./AdminDashboard";
import { Card, CardContent } from "../../components/ui/card";
import { Button } from "../../components/ui/button";
import { Input } from "../../components/ui/input";
import { Label } from "../../components/ui/label";
import { Badge } from "../../components/ui/badge";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "../../components/ui/dialog";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "../../components/ui/table";
import { API } from "../../App";

const AdminPromoCodes = () => {
  const [codes, setCodes] = useState([]);
  const [loading, setLoading] = useState(true);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [formData, setFormData] = useState({
    code: "",
    discount_percent: 0,
    discount_amount: 0,
    max_uses: 0,
    min_amount: 0,
    valid_until: ""
  });

  useEffect(() => {
    fetchCodes();
  }, []);

  const fetchCodes = async () => {
    try {
      const response = await axios.get(`${API}/admin/promo-codes`);
      setCodes(response.data);
    } catch (error) {
      toast.error("Failed to load promo codes");
    } finally {
      setLoading(false);
    }
  };

  const openCreateDialog = () => {
    setFormData({
      code: "",
      discount_percent: 0,
      discount_amount: 0,
      max_uses: 0,
      min_amount: 0,
      valid_until: ""
    });
    setDialogOpen(true);
  };

  const handleSubmit = async () => {
    if (!formData.code) {
      toast.error("Please enter a code");
      return;
    }

    if (formData.discount_percent === 0 && formData.discount_amount === 0) {
      toast.error("Please set a discount");
      return;
    }

    try {
      const data = { ...formData };
      if (!data.valid_until) delete data.valid_until;

      await axios.post(`${API}/admin/promo-codes`, data);
      toast.success("Promo code created");
      setDialogOpen(false);
      fetchCodes();
    } catch (error) {
      toast.error(error.response?.data?.detail || "Creation failed");
    }
  };

  const handleDelete = async (code) => {
    if (!confirm(`Delete promo code ${code}?`)) return;

    try {
      await axios.delete(`${API}/admin/promo-codes/${code}`);
      toast.success("Promo code deleted");
      fetchCodes();
    } catch (error) {
      toast.error(error.response?.data?.detail || "Delete failed");
    }
  };

  const formatDate = (dateStr) => {
    if (!dateStr) return "No expiry";
    return new Date(dateStr).toLocaleDateString();
  };

  return (
    <AdminLayout title="Promo Codes">
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <p className="text-muted-foreground">Manage promotional codes</p>
          <Button onClick={openCreateDialog} data-testid="add-promo-btn">
            <Plus className="w-5 h-5 mr-2" />
            Add Promo Code
          </Button>
        </div>

        <Card>
          <CardContent className="p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Code</TableHead>
                  <TableHead>Discount</TableHead>
                  <TableHead>Min Amount</TableHead>
                  <TableHead>Uses</TableHead>
                  <TableHead>Valid Until</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {codes.map((code) => (
                  <TableRow key={code.id}>
                    <TableCell className="font-mono font-semibold">{code.code}</TableCell>
                    <TableCell>
                      <div className="flex items-center gap-2">
                        {code.discount_percent > 0 ? (
                          <>
                            <Percent className="w-4 h-4 text-accent" />
                            {code.discount_percent}%
                          </>
                        ) : (
                          <>
                            <DollarSign className="w-4 h-4 text-accent" />
                            ${code.discount_amount}
                          </>
                        )}
                      </div>
                    </TableCell>
                    <TableCell>${code.min_amount}</TableCell>
                    <TableCell>
                      {code.uses} / {code.max_uses > 0 ? code.max_uses : "∞"}
                    </TableCell>
                    <TableCell className="text-sm">{formatDate(code.valid_until)}</TableCell>
                    <TableCell>
                      <Badge variant="outline" className={code.active ? "bg-green-500/10 text-green-600" : "bg-red-500/10 text-red-600"}>
                        {code.active ? "Active" : "Inactive"}
                      </Badge>
                    </TableCell>
                    <TableCell className="text-right">
                      <Button size="sm" variant="ghost" onClick={() => handleDelete(code.code)}>
                        <Trash2 className="w-4 h-4 text-destructive" />
                      </Button>
                    </TableCell>
                  </TableRow>
                ))}
                {codes.length === 0 && (
                  <TableRow>
                    <TableCell colSpan={7} className="text-center py-8 text-muted-foreground">
                      No promo codes found
                    </TableCell>
                  </TableRow>
                )}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      </div>

      {/* Create Dialog */}
      <Dialog open={dialogOpen} onOpenChange={setDialogOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>Create Promo Code</DialogTitle>
          </DialogHeader>
          <div className="space-y-4 py-4">
            <div className="space-y-2">
              <Label>Code</Label>
              <Input
                value={formData.code}
                onChange={(e) => setFormData({ ...formData, code: e.target.value.toUpperCase() })}
                placeholder="SAVE20"
                className="font-mono"
                data-testid="promo-code-input"
              />
            </div>
            <div className="grid grid-cols-2 gap-4">
              <div className="space-y-2">
                <Label>Discount %</Label>
                <Input
                  type="number"
                  value={formData.discount_percent}
                  onChange={(e) => setFormData({ ...formData, discount_percent: parseFloat(e.target.value), discount_amount: 0 })}
                  min={0}
                  max={100}
                  data-testid="promo-percent"
                />
              </div>
              <div className="space-y-2">
                <Label>Or Fixed Amount ($)</Label>
                <Input
                  type="number"
                  step="0.01"
                  value={formData.discount_amount}
                  onChange={(e) => setFormData({ ...formData, discount_amount: parseFloat(e.target.value), discount_percent: 0 })}
                  min={0}
                  data-testid="promo-amount"
                />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-4">
              <div className="space-y-2">
                <Label>Max Uses (0 = unlimited)</Label>
                <Input
                  type="number"
                  value={formData.max_uses}
                  onChange={(e) => setFormData({ ...formData, max_uses: parseInt(e.target.value) })}
                  min={0}
                  data-testid="promo-max-uses"
                />
              </div>
              <div className="space-y-2">
                <Label>Min Order Amount ($)</Label>
                <Input
                  type="number"
                  step="0.01"
                  value={formData.min_amount}
                  onChange={(e) => setFormData({ ...formData, min_amount: parseFloat(e.target.value) })}
                  min={0}
                  data-testid="promo-min-amount"
                />
              </div>
            </div>
            <div className="space-y-2">
              <Label>Valid Until (optional)</Label>
              <Input
                type="date"
                value={formData.valid_until}
                onChange={(e) => setFormData({ ...formData, valid_until: e.target.value })}
                data-testid="promo-valid-until"
              />
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setDialogOpen(false)}>Cancel</Button>
            <Button onClick={handleSubmit} data-testid="create-promo-btn">Create</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </AdminLayout>
  );
};

export default AdminPromoCodes;
