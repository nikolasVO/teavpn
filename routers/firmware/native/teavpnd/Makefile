# Copy this directory to package/teavpnd in the pinned OpenWrt SDK/source tree.
include $(TOPDIR)/rules.mk

PKG_NAME:=teavpnd
PKG_VERSION:=0.1.0
PKG_RELEASE:=1
PKG_BUILD_DIR:=$(BUILD_DIR)/$(PKG_NAME)-$(PKG_VERSION)
PKG_BUILD_PARALLEL:=1
PKG_INSTALL:=1

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/cmake.mk

define Package/teavpnd
  SECTION:=net
  CATEGORY:=Network
  TITLE:=TeaVPN native management workers
  DEPENDS:=+libubus +libubox +libblobmsg-json +libjson-c
endef

define Package/teavpnd/description
 Native serialized TeaVPN VPN reachability probes. The existing controller
 owns scheduling; Xray, authorization, network changes and subscription
 enforcement keep their independent implementations during migration.
endef

define Build/Prepare
	$(INSTALL_DIR) $(PKG_BUILD_DIR)
	$(CP) ./src ./CMakeLists.txt $(PKG_BUILD_DIR)/
endef

CMAKE_OPTIONS += -DBUILD_TESTING=OFF

define Package/teavpnd/install
	$(INSTALL_DIR) $(1)/usr/sbin
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/sbin/teavpnd $(1)/usr/sbin/teavpnd
endef

$(eval $(call BuildPackage,teavpnd))
