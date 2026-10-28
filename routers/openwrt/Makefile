# Local SDK package source. Populate files/ with stage_package.py first.
include $(TOPDIR)/rules.mk

PKG_NAME:=teavpn-console
PKG_VERSION:=0.1.0
PKG_RELEASE:=1
PKG_BUILD_DIR:=$(BUILD_DIR)/$(PKG_NAME)-$(PKG_VERSION)

include $(INCLUDE_DIR)/package.mk

define Package/teavpn-console
  SECTION:=net
  CATEGORY:=Network
  SUBMENU:=Web Servers/Proxies
  TITLE:=TEA VPN local router planning console
  MAINTAINER:=TEA VPN
  DEPENDS:=+uhttpd
  PKGARCH:=all
endef

define Package/teavpn-console/description
 Browser-local router plans and validation served at /teavpn/.
 This package installs static files only. It does not configure a VPN,
 change network settings, or provide a device control API.
endef

define Build/Prepare
	$(INSTALL_DIR) $(PKG_BUILD_DIR)
	$(CP) ./files/. $(PKG_BUILD_DIR)/
endef

define Build/Configure
endef

define Build/Compile
endef

define Package/teavpn-console/install
	$(INSTALL_DIR) $(1)/www/teavpn
	$(CP) $(PKG_BUILD_DIR)/. $(1)/www/teavpn/
endef

$(eval $(call BuildPackage,teavpn-console))
